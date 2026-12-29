"""Parse executable TypeScript examples from Markdown documents."""

from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Final, override

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path
    from typing import Literal


_TOOLCHAIN_KEYS: Final = frozenset(
    {
        "node",
        "typescript",
        "eslint",
        "typescript_eslint",
        "test_runner",
        "dependencies",
    }
)
_PROOF_KEYS: Final = frozenset({"file", "test"})
_EXACT_VERSION_RE: Final = re.compile(r"^\d+\.\d+\.\d+$")
_TEST_RUNNER_RE: Final = re.compile(
    r"^(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*@\d+\.\d+\.\d+$"
)
_FENCE_OPEN_RE: Final = re.compile(r"^```(?P<language>[A-Za-z0-9+-]*)[ \t]*$")
_FENCE_CLOSE_RE: Final = re.compile(r"^```[ \t]*$")
_MARKER_RE: Final = re.compile(
    r"^// example: (?P<kind>good|bad-gate|bad-behavior|illustrative)$"
)
_METADATA_RE: Final = re.compile(r"^// (?P<key>[a-z-]+): (?P<value>.*)$")
_RESERVED_METADATA_RE: Final = re.compile(
    r"^//[ \t]*(?:example|expect-diagnostic|example-id|expect-proof|reason)\b"
)
_DIAGNOSTIC_RE: Final = re.compile(r"^[a-z][a-z0-9_-]*:[A-Za-z0-9@/_.-]+$")
_IDENTIFIER_RE: Final = re.compile(r"^[A-Za-z0-9_.-]+$")
_YAML_RE: Final = re.compile(
    r'^(?P<indent> *)(?P<key>"[^"\\]+"|[A-Za-z0-9_@./-]+):(?: (?P<value>.*))?$'
)
_FORBIDDEN_METADATA: Final = {
    "good": ("diagnostic", "proof", "reason", "example_id"),
    "bad-gate": ("proof", "reason", "example_id"),
    "bad-behavior": ("diagnostic", "reason"),
    "illustrative": ("diagnostic", "proof", "example_id"),
}
_TYPESCRIPT_LANGUAGES: Final = frozenset({"ts", "typescript", "tsx", "mts", "cts"})


class MarkerError(ValueError):
    """A document's executable-example metadata is invalid."""

    @override
    def __init__(self, path: Path, line: int, message: str) -> None:
        self.path = path
        self.line = line
        self.message = message
        super().__init__(f"{path}:{line}: {message}")


@dataclass(frozen=True)
class Toolchain:
    """Exact versions used to execute a document's examples."""

    node: str
    typescript: str
    eslint: str
    typescript_eslint: str
    test_runner: str
    dependencies: Mapping[str, str]


@dataclass(frozen=True)
class Proof:
    """A test that proves a behavior-focused example is incorrect."""

    key: str
    file: str
    test: str


@dataclass(frozen=True)
class ExampleBlock:
    """One validated TypeScript-family fenced example."""

    path: Path
    line: int
    language: str
    kind: Literal["good", "bad-gate", "bad-behavior", "illustrative"]
    body: str
    toolchain: Toolchain
    diagnostic: str | None
    proof: Proof | None
    reason: str | None
    example_id: str | None


@dataclass(frozen=True)
class _YamlLine:
    indent: int
    key: str
    value: str | None
    line: int


@dataclass(frozen=True)
class _ProofDefinition:
    proof: Proof
    line: int


@dataclass(frozen=True)
class _Metadata:
    diagnostic: tuple[str, ...]
    proof: tuple[str, ...]
    reason: tuple[str, ...]
    example_id: tuple[str, ...]


def parse_document(path: Path) -> tuple[ExampleBlock, ...]:
    """Return immutable executable examples from *path* in document order."""
    lines = path.read_text(encoding="utf-8").splitlines()
    content_start, toolchain, proofs = _parse_frontmatter(path, lines)
    examples: list[ExampleBlock] = []
    example_ids: set[str] = set()
    used_proofs: set[str] = set()
    index = content_start
    while index < len(lines):
        line = lines[index]
        if not line.startswith("```"):
            index += 1
            continue
        language = _fence_language(line)
        if language not in _TYPESCRIPT_LANGUAGES:
            closing_index = _find_closing_fence(path, lines, index, strict=False)
            if closing_index is None:
                break
            index = closing_index + 1
            continue
        fence = _FENCE_OPEN_RE.fullmatch(line)
        if fence is None:
            raise MarkerError(path, index + 1, "malformed opening fence")
        closing_index = _find_closing_fence(path, lines, index, strict=True)
        if closing_index is None:
            raise MarkerError(path, index + 1, "unterminated fenced block")
        example = _parse_example(
            path=path,
            opening_line=index + 1,
            language=fence.group("language"),
            body_lines=lines[index + 1 : closing_index],
            toolchain=toolchain,
            proofs=proofs,
            example_ids=example_ids,
        )
        if example.proof is not None:
            used_proofs.add(example.proof.key)
        examples.append(example)
        index = closing_index + 1
    _reject_unused_proofs(path, proofs, used_proofs)
    return tuple(examples)


def _parse_frontmatter(
    path: Path, lines: Sequence[str]
) -> tuple[int, Toolchain, MappingProxyType[str, _ProofDefinition]]:
    if not lines or lines[0] != "---":
        raise MarkerError(path, 1, "missing YAML frontmatter")
    closing_line = _frontmatter_closing_line(path, lines)
    entries = _parse_yaml_lines(path, lines[1:closing_line], start_line=2)
    groups = _frontmatter_groups(path, entries)
    toolchain_line = _section_line(entries, "example_toolchain")
    toolchain = _parse_toolchain(
        path, groups["example_toolchain"], section_line=toolchain_line
    )
    proofs = _parse_proofs(path, groups["example_proofs"])
    return closing_line + 1, toolchain, MappingProxyType(proofs)


def _section_line(entries: tuple[_YamlLine, ...], key: str) -> int:
    return next(
        entry.line for entry in entries if entry.indent == 0 and entry.key == key
    )


def _frontmatter_closing_line(path: Path, lines: Sequence[str]) -> int:
    for index, line in enumerate(lines[1:], start=1):
        if line == "---":
            return index
    raise MarkerError(path, 1, "unterminated frontmatter")


def _parse_yaml_lines(
    path: Path, lines: Sequence[str], *, start_line: int
) -> tuple[_YamlLine, ...]:
    entries: list[_YamlLine] = []
    for offset, line in enumerate(lines):
        if not line.strip():
            continue
        match = _YAML_RE.fullmatch(line)
        if match is None:
            raise MarkerError(path, start_line + offset, "malformed YAML frontmatter")
        raw_key = match.group("key")
        entries.append(
            _YamlLine(
                indent=len(match.group("indent")),
                key=_yaml_string(path, start_line + offset, raw_key),
                value=_yaml_value(path, start_line + offset, match.group("value")),
                line=start_line + offset,
            )
        )
    return tuple(entries)


def _yaml_string(path: Path, line: int, value: str) -> str:
    if value.startswith('"'):
        if not value.endswith('"'):
            raise MarkerError(path, line, "unterminated quoted YAML string")
        return value[1:-1]
    return value


def _yaml_value(path: Path, line: int, value: str | None) -> str | None:
    if value is None:
        return None
    parsed = _yaml_string(path, line, value)
    if not parsed:
        raise MarkerError(path, line, "YAML values must be nonempty strings")
    return parsed


def _frontmatter_groups(
    path: Path, entries: tuple[_YamlLine, ...]
) -> MappingProxyType[str, tuple[_YamlLine, ...]]:
    groups: dict[str, tuple[_YamlLine, ...]] = {}
    top_indexes = [index for index, entry in enumerate(entries) if entry.indent == 0]
    if top_indexes and top_indexes[0] > 0:
        raise MarkerError(
            path,
            entries[0].line,
            "frontmatter entries cannot precede a top-level section",
        )
    for position, index in enumerate(top_indexes):
        entry = entries[index]
        if entry.value is not None:
            raise MarkerError(
                path, entry.line, "frontmatter sections cannot have scalar values"
            )
        if entry.key not in {"example_toolchain", "example_proofs"}:
            raise MarkerError(
                path, entry.line, f"unknown frontmatter field {entry.key!r}"
            )
        if entry.key in groups:
            raise MarkerError(path, entry.line, f"conflicting {entry.key} declarations")
        next_index = (
            top_indexes[position + 1]
            if position + 1 < len(top_indexes)
            else len(entries)
        )
        groups[entry.key] = entries[index + 1 : next_index]
    missing = {"example_toolchain", "example_proofs"}.difference(groups)
    if missing:
        raise MarkerError(
            path, 1, f"missing required frontmatter field {min(missing)!r}"
        )
    return MappingProxyType(groups)


def _parse_toolchain(
    path: Path, entries: tuple[_YamlLine, ...], *, section_line: int
) -> Toolchain:
    values: dict[str, str] = {}
    lines: dict[str, int] = {}
    dependencies: dict[str, str] = {}
    current: str | None = None
    for entry in entries:
        if entry.indent == 2:
            _check_toolchain_field(path, entry, lines)
            lines[entry.key] = entry.line
            values[entry.key] = entry.value or ""
            current = entry.key
        elif entry.indent == 4:
            if current != "dependencies":
                raise MarkerError(
                    path,
                    entry.line,
                    "toolchain mappings are only valid under dependencies",
                )
            dependencies[entry.key] = _dependency_version(path, entry, dependencies)
        else:
            raise MarkerError(path, entry.line, "invalid toolchain indentation")
    missing = _TOOLCHAIN_KEYS.difference(lines)
    if missing:
        raise MarkerError(
            path, section_line, f"missing required toolchain field {min(missing)!r}"
        )
    for key, line in lines.items():
        if key == "test_runner":
            _require_test_runner(path, line, values[key])
        elif key != "dependencies":
            _require_exact_version(path, line, values[key])
    return Toolchain(
        node=values["node"],
        typescript=values["typescript"],
        eslint=values["eslint"],
        typescript_eslint=values["typescript_eslint"],
        test_runner=values["test_runner"],
        dependencies=MappingProxyType(dependencies),
    )


def _check_toolchain_field(
    path: Path, entry: _YamlLine, seen: Mapping[str, int]
) -> None:
    if entry.key not in _TOOLCHAIN_KEYS:
        raise MarkerError(path, entry.line, f"unknown toolchain field {entry.key!r}")
    if entry.key in seen:
        raise MarkerError(
            path, entry.line, f"conflicting toolchain field {entry.key!r}"
        )
    if entry.key == "dependencies":
        if entry.value is not None:
            raise MarkerError(path, entry.line, "dependencies must be a mapping")
    elif entry.value is None:
        raise MarkerError(
            path, entry.line, f"toolchain field {entry.key!r} is required"
        )


def _dependency_version(path: Path, entry: _YamlLine, seen: Mapping[str, str]) -> str:
    if entry.value is None:
        raise MarkerError(path, entry.line, "dependency versions must be strings")
    if entry.key in seen:
        raise MarkerError(path, entry.line, f"conflicting dependency {entry.key!r}")
    _require_exact_version(path, entry.line, entry.value)
    return entry.value


def _require_exact_version(path: Path, line: int, version: str) -> None:
    if _EXACT_VERSION_RE.fullmatch(version) is None:
        raise MarkerError(path, line, f"version {version!r} must be exact")


def _require_test_runner(path: Path, line: int, test_runner: str) -> None:
    if _TEST_RUNNER_RE.fullmatch(test_runner) is None:
        raise MarkerError(
            path,
            line,
            "test_runner must use a named exact version such as 'vitest@4.0.0'",
        )


def _parse_proofs(
    path: Path, entries: tuple[_YamlLine, ...]
) -> dict[str, _ProofDefinition]:
    proofs: dict[str, _ProofDefinition] = {}
    current: _YamlLine | None = None
    fields: dict[str, str] = {}
    for entry in entries:
        if entry.indent == 2:
            _finish_proof(path, current, fields, proofs)
            _check_proof_key(path, entry, proofs)
            current, fields = entry, {}
        elif entry.indent == 4:
            if current is None:
                raise MarkerError(path, entry.line, "proof fields require a proof key")
            fields[entry.key] = _proof_field(path, entry, fields)
        else:
            raise MarkerError(path, entry.line, "invalid proof indentation")
    _finish_proof(path, current, fields, proofs)
    return proofs


def _finish_proof(
    path: Path,
    key: _YamlLine | None,
    fields: Mapping[str, str],
    proofs: dict[str, _ProofDefinition],
) -> None:
    if key is not None:
        proof = _proof_from_fields(path, key.line, key.key, fields)
        proofs[key.key] = _ProofDefinition(proof=proof, line=key.line)


def _check_proof_key(
    path: Path, entry: _YamlLine, seen: Mapping[str, _ProofDefinition]
) -> None:
    if entry.value is not None:
        raise MarkerError(path, entry.line, "proof definitions must be mappings")
    if entry.key in seen:
        raise MarkerError(path, entry.line, f"conflicting proof {entry.key!r}")
    if _IDENTIFIER_RE.fullmatch(entry.key) is None:
        raise MarkerError(path, entry.line, "proof key must be an identifier")


def _proof_field(path: Path, entry: _YamlLine, seen: Mapping[str, str]) -> str:
    if entry.key not in _PROOF_KEYS:
        raise MarkerError(path, entry.line, f"unknown proof field {entry.key!r}")
    if entry.value is None:
        raise MarkerError(path, entry.line, f"proof field {entry.key!r} is required")
    if entry.key in seen:
        raise MarkerError(path, entry.line, f"conflicting proof field {entry.key!r}")
    return entry.value


def _proof_from_fields(
    path: Path, line: int, key: str, fields: Mapping[str, str]
) -> Proof:
    missing = _PROOF_KEYS.difference(fields)
    if missing:
        raise MarkerError(path, line, f"missing required proof field {min(missing)!r}")
    return Proof(key=key, file=fields["file"], test=fields["test"])


def _fence_language(line: str) -> str:
    info = line[3:].strip()
    return info.split(None, 1)[0] if info else ""


def _find_closing_fence(
    path: Path, lines: Sequence[str], opening_index: int, *, strict: bool
) -> int | None:
    for index in range(opening_index + 1, len(lines)):
        candidate = lines[index]
        if _FENCE_CLOSE_RE.fullmatch(candidate) is not None:
            return index
        if strict and candidate.startswith("```"):
            raise MarkerError(path, opening_index + 1, "malformed closing fence")
    if strict:
        raise MarkerError(path, opening_index + 1, "unterminated fenced block")
    return None


def _parse_example(
    *,
    path: Path,
    opening_line: int,
    language: str,
    body_lines: Sequence[str],
    toolchain: Toolchain,
    proofs: Mapping[str, _ProofDefinition],
    example_ids: set[str],
) -> ExampleBlock:
    marker_line = next((line for line in body_lines if line.strip()), None)
    if marker_line is None:
        raise MarkerError(
            path, opening_line, "first nonblank line must be an example marker"
        )
    marker = _MARKER_RE.fullmatch(marker_line)
    if marker is None:
        raise MarkerError(
            path, opening_line, "first nonblank line must be a valid example marker"
        )
    metadata = _parse_metadata(path, opening_line, body_lines)
    kind = marker.group("kind")
    return _validate_example(
        path=path,
        opening_line=opening_line,
        language=language,
        kind=kind,
        body="\n".join(body_lines),
        toolchain=toolchain,
        metadata=metadata,
        proofs=proofs,
        example_ids=example_ids,
    )


def _parse_metadata(
    path: Path, opening_line: int, body_lines: Sequence[str]
) -> _Metadata:
    values: dict[str, list[str]] = {
        "expect-diagnostic": [],
        "expect-proof": [],
        "reason": [],
        "example-id": [],
    }
    marker_seen = False
    for line in body_lines:
        if _MARKER_RE.fullmatch(line) is not None:
            if marker_seen:
                raise MarkerError(path, opening_line, "unknown marker line")
            marker_seen = True
            continue
        match = _METADATA_RE.fullmatch(line)
        if match is None:
            if _RESERVED_METADATA_RE.match(line) is not None:
                raise MarkerError(path, opening_line, "malformed reserved metadata")
            continue
        key = match.group("key")
        if key not in values:
            raise MarkerError(path, opening_line, f"unknown metadata key {key!r}")
        value = match.group("value").strip()
        if not value:
            raise MarkerError(
                path, opening_line, "reserved metadata values must be nonempty"
            )
        values[key].append(value)
    return _Metadata(
        diagnostic=tuple(values["expect-diagnostic"]),
        proof=tuple(values["expect-proof"]),
        reason=tuple(values["reason"]),
        example_id=tuple(values["example-id"]),
    )


def _validate_example(
    *,
    path: Path,
    opening_line: int,
    language: str,
    kind: str,
    body: str,
    toolchain: Toolchain,
    metadata: _Metadata,
    proofs: Mapping[str, _ProofDefinition],
    example_ids: set[str],
) -> ExampleBlock:
    _forbid_metadata(path, opening_line, metadata, _FORBIDDEN_METADATA[kind])
    diagnostic: str | None = None
    proof: Proof | None = None
    reason: str | None = None
    example_id: str | None = None
    if kind == "bad-gate":
        diagnostic = _gate_diagnostic(path, opening_line, metadata)
    elif kind == "bad-behavior":
        example_id, proof = _behavior_proof(
            path, opening_line, metadata, proofs, example_ids
        )
        example_ids.add(example_id)
    elif kind == "illustrative":
        if len(metadata.reason) != 1:
            raise MarkerError(
                path, opening_line, "illustrative requires one nonempty reason"
            )
        reason = metadata.reason[0]
    return ExampleBlock(
        path=path,
        line=opening_line,
        language=language,
        kind=kind,
        body=body,
        toolchain=toolchain,
        diagnostic=diagnostic,
        proof=proof,
        reason=reason,
        example_id=example_id,
    )


def _gate_diagnostic(path: Path, line: int, metadata: _Metadata) -> str:
    if len(metadata.diagnostic) != 1:
        raise MarkerError(path, line, "bad-gate requires exactly one expect-diagnostic")
    diagnostic = metadata.diagnostic[0]
    if _DIAGNOSTIC_RE.fullmatch(diagnostic) is None:
        raise MarkerError(
            path, line, "expect-diagnostic must name a tool and rule or code"
        )
    return diagnostic


def _behavior_proof(
    path: Path,
    line: int,
    metadata: _Metadata,
    proofs: Mapping[str, _ProofDefinition],
    example_ids: set[str],
) -> tuple[str, Proof]:
    if len(metadata.example_id) != 1 or len(metadata.proof) != 1:
        raise MarkerError(
            path, line, "bad-behavior requires one example-id and one expect-proof"
        )
    names = (metadata.example_id[0], metadata.proof[0])
    if not all(_IDENTIFIER_RE.fullmatch(name) for name in names):
        raise MarkerError(path, line, "example-id and expect-proof must be identifiers")
    example_id, proof_key = names
    if example_id in example_ids:
        raise MarkerError(path, line, f"duplicate example-id {example_id!r}")
    definition = proofs.get(proof_key)
    if definition is None:
        raise MarkerError(path, line, f"unknown proof {proof_key!r}")
    return example_id, definition.proof


def _forbid_metadata(
    path: Path, line: int, metadata: _Metadata, fields: tuple[str, ...]
) -> None:
    for field in fields:
        if getattr(metadata, field):
            raise MarkerError(
                path,
                line,
                f"this example kind does not allow {field.replace('_', '-')}",
            )


def _reject_unused_proofs(
    path: Path, proofs: Mapping[str, _ProofDefinition], used_proofs: set[str]
) -> None:
    for key in sorted(set(proofs).difference(used_proofs)):
        raise MarkerError(path, proofs[key].line, f"unused proof {key!r}")
