"""Execute validated TypeScript documentation examples in isolated projects."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

from doc_markers import parse_document

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from typing import TypeGuard

    from doc_markers import ExampleBlock, Toolchain


_PACKAGE_NAME: Final = "documented-typescript-example"
_IMPORT_RE: Final = re.compile(
    r"""(?mx)
    ^\s*(?:import|export)\s+
    (?:[^"']*?\s+from\s+)?
    ["'](?P<specifier>[^"']+)["']
    """
)
_ESLINT_RULE_RE: Final = re.compile(r'"ruleId":"(?P<rule>[^"]+)"')
_ESLINT_FILE_RULE_RE: Final = re.compile(
    r'"filePath":"(?P<path>[^"]+)".*?"ruleId":"(?P<rule>[^"]+)"', re.DOTALL
)
_TSC_CODE_RE: Final = re.compile(r"\b(?P<code>TS\d+)\b")
_TSC_FILE_DIAGNOSTIC_RE: Final = re.compile(
    r"(?m)^(?P<path>[^\n(]+)\(\d+,\d+\): error (?P<code>TS\d+):"
)
_TEST_DECLARATION_RE: Final = re.compile(
    r"""(?m)\b(?:test|it)\s*\(\s*["'](?P<name>[^"']+)["']"""
)
_NODE_BUILTINS: Final = frozenset(
    {
        "assert",
        "assert/strict",
        "async_hooks",
        "buffer",
        "child_process",
        "cluster",
        "console",
        "constants",
        "crypto",
        "dgram",
        "diagnostics_channel",
        "dns",
        "dns/promises",
        "domain",
        "events",
        "fs",
        "fs/promises",
        "http",
        "http2",
        "https",
        "inspector",
        "module",
        "net",
        "os",
        "path",
        "path/posix",
        "path/win32",
        "perf_hooks",
        "process",
        "punycode",
        "querystring",
        "readline",
        "readline/promises",
        "repl",
        "stream",
        "stream/consumers",
        "stream/promises",
        "stream/web",
        "string_decoder",
        "sys",
        "timers",
        "timers/promises",
        "tls",
        "trace_events",
        "tty",
        "url",
        "util",
        "util/types",
        "v8",
        "vm",
        "wasi",
        "worker_threads",
        "zlib",
    }
)


class DocumentExampleError(ValueError):
    """A document example cannot be executed safely."""


class DocumentExampleInfrastructureError(RuntimeError):
    """The local environment lacks an explicitly required executable."""


class DocumentExampleOfflineCacheMissError(DocumentExampleInfrastructureError):
    """pnpm confirmed that an otherwise valid offline store lacks packages."""


@dataclass(frozen=True)
class GeneratedModule:
    """A generated source module and the documented block that produced it."""

    example: ExampleBlock
    path: Path


@dataclass(frozen=True)
class CommandResult:
    """A completed tool invocation with captured text output."""

    command: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str


@dataclass(frozen=True)
class _LockEntry:
    key: str
    body: str


@dataclass(frozen=True)
class _ImporterDependency:
    specifier: str
    resolution: str


@dataclass(frozen=True)
class _Token:
    kind: str
    value: str


@dataclass(frozen=True)
class _JsonObject:
    values: Mapping[str, object]


def canonical_toolchain_bytes(toolchain: Toolchain) -> bytes:
    """Return the byte-level identity of one parsed toolchain."""
    payload = {
        "dependencies": dict(sorted(toolchain.dependencies.items())),
        "eslint": toolchain.eslint,
        "node": toolchain.node,
        "test_runner": toolchain.test_runner,
        "typescript": toolchain.typescript,
        "typescript_eslint": toolchain.typescript_eslint,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def toolchain_hash(toolchain: Toolchain) -> str:
    """Return the lowercase SHA-256 directory name for *toolchain*."""
    return hashlib.sha256(canonical_toolchain_bytes(toolchain)).hexdigest()


def package_json_bytes(toolchain: Toolchain) -> bytes:
    """Return the deterministic package manifest for *toolchain*."""
    runner_name, runner_version = _split_runner(toolchain.test_runner)
    dependencies = dict(toolchain.dependencies)
    dev_dependencies = {
        **dependencies,
        "eslint": toolchain.eslint,
        runner_name: runner_version,
        "typescript": toolchain.typescript,
        "typescript-eslint": toolchain.typescript_eslint,
    }
    package = {
        "engines": {"node": toolchain.node},
        "name": _PACKAGE_NAME,
        "private": True,
        "type": "module",
        "devDependencies": dict(sorted(dev_dependencies.items())),
    }
    return (json.dumps(package, sort_keys=True, separators=(",", ":")) + "\n").encode(
        "utf-8"
    )


def toolchain_directory(toolchains_root: Path, toolchain: Toolchain) -> Path:
    """Return the only supported cache directory for *toolchain*."""
    return toolchains_root / toolchain_hash(toolchain)


def validate_toolchain(toolchains_root: Path, toolchain: Toolchain) -> Path:
    """Verify cached manifest bytes and lockfile before any install or command."""
    directory = toolchain_directory(toolchains_root, toolchain)
    if not directory.is_dir():
        raise DocumentExampleError(f"unsupported toolchain {toolchain_hash(toolchain)}")
    resolved = _resolve_toolchain_directory(directory)
    validate_staged_toolchain(resolved, toolchain)
    return directory


def validate_staged_toolchain(directory: Path, toolchain: Toolchain) -> None:
    """Verify all required cache files in an unpublished immutable version."""
    _verify_bytes(directory / "toolchain.json", canonical_toolchain_bytes(toolchain))
    _verify_bytes(directory / "package.json", package_json_bytes(toolchain))
    lockfile = directory / "pnpm-lock.yaml"
    if not lockfile.is_file() or not lockfile.read_bytes():
        raise DocumentExampleError(
            f"missing pnpm lockfile for {toolchain_hash(toolchain)}"
        )
    _validate_lockfile(lockfile, toolchain)


def _resolve_toolchain_directory(pointer: Path) -> Path:
    if not pointer.is_symlink():
        return pointer
    try:
        resolved = pointer.resolve(strict=True)
    except OSError as error:
        raise DocumentExampleError(f"broken toolchain pointer {pointer}") from error
    versions = pointer.parent / ".versions"
    if not resolved.is_dir() or not resolved.is_relative_to(versions.resolve()):
        raise DocumentExampleError(f"invalid toolchain pointer {pointer}")
    return resolved


def generate_modules(
    examples: Sequence[ExampleBlock], output_directory: Path
) -> tuple[GeneratedModule, ...]:
    """Generate one module for each non-illustrative document block."""
    generated = tuple(
        GeneratedModule(
            example=example,
            path=output_directory / f"example-{index}.{_extension(example.language)}",
        )
        for index, example in enumerate(examples, start=1)
        if example.kind != "illustrative"
    )
    _validate_imports(generated)
    output_directory.mkdir(parents=True, exist_ok=True)
    for module in generated:
        module.path.write_text(_source_body(module.example.body), encoding="utf-8")
    return generated


def run_document(
    document: Path,
    toolchains_root: Path,
    *,
    pnpm_command: Sequence[str] = ("pnpm",),
    runtime_example_numbers: Sequence[int] = (),
) -> tuple[GeneratedModule, ...]:
    """Run every executable block without modifying *document* or its source tree."""
    examples = parse_document(document)
    if not examples:
        raise DocumentExampleError(f"{document}: no executable TypeScript examples")
    _require_command(pnpm_command)
    cached_toolchain = validate_toolchain(toolchains_root, examples[0].toolchain)
    with tempfile.TemporaryDirectory(prefix="typescript-doc-example-") as temporary:
        project = Path(temporary)
        _copy_toolchain(cached_toolchain, project)
        generated = generate_modules(examples, project / "generated")
        _copy_proofs(document, generated, project)
        _write_configs(project, examples[0].toolchain)
        _install_offline(project, pnpm_command)
        _run_gates(project, generated, pnpm_command)
        _run_runtime_examples(project, generated, pnpm_command, runtime_example_numbers)
        _run_behavior_proofs(project, generated, pnpm_command)
        return generated


def expected_diagnostics(result: CommandResult, tool: str) -> frozenset[str]:
    """Extract stable lint or compiler diagnostic identities from tool output."""
    output = result.stdout + result.stderr
    if tool == "eslint":
        return frozenset(
            f"eslint:{match.group('rule')}"
            for match in _ESLINT_RULE_RE.finditer(output)
        )
    if tool == "tsc":
        return frozenset(
            f"tsc:{match.group('code')}" for match in _TSC_CODE_RE.finditer(output)
        )
    raise DocumentExampleError(f"unsupported diagnostic tool {tool!r}")


def tsc_diagnostics_for(result: CommandResult, source: Path) -> frozenset[str]:
    """Return compiler diagnostics emitted for exactly one generated source file."""
    expected_path = source.as_posix()
    return frozenset(
        f"tsc:{match.group('code')}"
        for match in _TSC_FILE_DIAGNOSTIC_RE.finditer(result.stdout + result.stderr)
        if Path(match.group("path")).as_posix() == expected_path
    )


def eslint_diagnostics_for(result: CommandResult, source: Path) -> frozenset[str]:
    """Return lint diagnostics emitted for exactly one generated source file."""
    expected_path = source.as_posix()
    return frozenset(
        f"eslint:{match.group('rule')}"
        for match in _ESLINT_FILE_RULE_RE.finditer(result.stdout + result.stderr)
        if Path(match.group("path")).as_posix().endswith(expected_path)
    )


def validate_expected_diagnostic(expected: str, actual: Iterable[str]) -> None:
    """Require exactly one declared diagnostic and no unexpected diagnostic."""
    actual_set = frozenset(actual)
    if expected not in actual_set:
        raise DocumentExampleError(f"missing expected diagnostic {expected!r}")
    unexpected = actual_set.difference({expected})
    if unexpected:
        raise DocumentExampleError(
            f"unexpected diagnostics: {', '.join(sorted(unexpected))}"
        )


def _verify_bytes(path: Path, expected: bytes) -> None:
    if not path.is_file():
        raise DocumentExampleError(f"missing {path.name}")
    if path.read_bytes() != expected:
        raise DocumentExampleError(f"{path.name} drift")


def _validate_lockfile(lockfile: Path, toolchain: Toolchain) -> None:
    lock_bytes = lockfile.read_bytes()
    if b"lockfileVersion:" not in lock_bytes or b"\nimporters:\n" not in lock_bytes:
        raise DocumentExampleError("pnpm-lock.yaml drift")
    runner_name, runner_version = _split_runner(toolchain.test_runner)
    expected_dependencies = {
        **toolchain.dependencies,
        "eslint": toolchain.eslint,
        runner_name: runner_version,
        "typescript": toolchain.typescript,
        "typescript-eslint": toolchain.typescript_eslint,
    }
    importer = _root_dependency_specifiers(lock_bytes.decode("utf-8"))
    if importer is None:
        raise DocumentExampleError("pnpm-lock.yaml drift")
    if {
        name: dependency.specifier for name, dependency in importer.items()
    } != expected_dependencies:
        raise DocumentExampleError("pnpm-lock.yaml drift")
    _validate_lock_graph(lock_bytes.decode("utf-8"), importer)


def _validate_lock_graph(
    lockfile: str, importer: Mapping[str, _ImporterDependency]
) -> None:
    packages = _lock_entries(lockfile, "packages")
    snapshots = _lock_entries(lockfile, "snapshots")
    if packages is None or snapshots is None or not snapshots:
        raise DocumentExampleError("pnpm-lock.yaml drift")
    package_keys = {entry.key for entry in packages}
    snapshot_keys = {entry.key for entry in snapshots}
    if (
        not package_keys
        or len(package_keys) != len(packages)
        or len(snapshot_keys) != len(snapshots)
        or any(not _valid_lock_key(key) for key in package_keys)
    ):
        raise DocumentExampleError("pnpm-lock.yaml drift")
    for entry in packages:
        if (
            re.search(
                r"(?m)^    resolution: \{[^\n}]*integrity: sha(?:1|256|384|512)-[^\s,}]+[^\n}]*\}$",
                entry.body,
            )
            is None
        ):
            raise DocumentExampleError("pnpm-lock.yaml drift")
    for name, dependency in importer.items():
        if f"{name}@{dependency.specifier}" not in package_keys:
            raise DocumentExampleError("pnpm-lock.yaml drift")
        if f"{name}@{dependency.resolution}" not in snapshot_keys:
            raise DocumentExampleError("pnpm-lock.yaml drift")
    _validate_reachable_graph(importer, package_keys, snapshots)


def _validate_reachable_graph(
    importer: Mapping[str, _ImporterDependency],
    package_keys: set[str],
    snapshots: tuple[_LockEntry, ...],
) -> None:
    snapshot_by_key = {entry.key: entry for entry in snapshots}
    pending = [
        f"{name}@{dependency.resolution}" for name, dependency in importer.items()
    ]
    visited_snapshots: set[str] = set()
    visited_packages: set[str] = set()
    while pending:
        snapshot_key = pending.pop()
        if snapshot_key in visited_snapshots:
            continue
        snapshot = snapshot_by_key.get(snapshot_key)
        if snapshot is None:
            raise DocumentExampleError("pnpm-lock.yaml drift")
        visited_snapshots.add(snapshot_key)
        package_key = snapshot_key.split("(", maxsplit=1)[0]
        if package_key not in package_keys:
            raise DocumentExampleError("pnpm-lock.yaml drift")
        visited_packages.add(package_key)
        for name, version in _snapshot_dependencies(snapshot.body):
            pending.append(f"{name}@{version}")
    if visited_packages != package_keys or visited_snapshots != set(snapshot_by_key):
        raise DocumentExampleError("pnpm-lock.yaml drift")


def _lock_entries(lockfile: str, section_name: str) -> tuple[_LockEntry, ...] | None:
    section = _lock_section(lockfile, section_name)
    if section is None:
        return None
    matches = tuple(
        re.finditer(r"(?m)^ {2}(?! )(?P<key>[^\n:]+):(?:[^\n]*)\n", section)
    )
    entries: list[_LockEntry] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(section)
        entries.append(
            _LockEntry(
                key=_unquote_key(match.group("key")), body=section[match.end() : end]
            )
        )
    return tuple(entries)


def _lock_section(lockfile: str, section_name: str) -> str | None:
    start = lockfile.find(f"\n{section_name}:\n")
    if start < 0:
        return None
    next_section = re.search(r"\n[^ \n][^:]*:\n", lockfile[start + 1 :])
    end = (
        start + 1 + next_section.start() if next_section is not None else len(lockfile)
    )
    return lockfile[start:end]


def _unquote_key(key: str) -> str:
    return key[1:-1] if key.startswith("'") and key.endswith("'") else key


def _valid_lock_key(key: str) -> bool:
    return (
        re.fullmatch(
            r"(?:@[A-Za-z0-9._-]+/[A-Za-z0-9._-]+|[A-Za-z0-9._-]+)@\d+\.\d+\.\d+(?:[-+][A-Za-z0-9._-]+)?(?:\([^\n]*\))?",
            key,
        )
        is not None
    )


def _snapshot_dependencies(snapshot: str) -> tuple[tuple[str, str], ...]:
    dependencies: list[tuple[str, str]] = []
    for section_name in ("dependencies", "optionalDependencies"):
        marker = f"    {section_name}:\n"
        start = snapshot.find(marker)
        if start < 0:
            continue
        body = snapshot[start + len(marker) :]
        next_section = re.search(r"\n    [^ \n][^:]*:\n", body)
        if next_section is not None:
            body = body[: next_section.start()]
        dependencies.extend(
            (_unquote_key(match.group("name")), match.group("version"))
            for match in re.finditer(
                r"(?m)^      (?P<name>[^\n:]+): (?P<version>[^\n]+)$", body
            )
        )
    return tuple(dependencies)


def _root_dependency_specifiers(lockfile: str) -> dict[str, _ImporterDependency] | None:
    importers_start = lockfile.find("\nimporters:\n")
    if importers_start < 0:
        return None
    root_start = lockfile.find("\n  .:\n", importers_start)
    if root_start < 0:
        return None
    next_importer = re.search(r"\n[^ \n][^:]*:\n", lockfile[root_start + 1 :])
    root_end = (
        root_start + 1 + next_importer.start()
        if next_importer is not None
        else len(lockfile)
    )
    root_importer = lockfile[root_start:root_end]
    dependencies_start = root_importer.find("\n    devDependencies:\n")
    if dependencies_start < 0:
        return None
    next_section = re.search(
        r"\n    [^ \n][^:]*:\n", root_importer[dependencies_start + 1 :]
    )
    dependencies_end = (
        dependencies_start + 1 + next_section.start()
        if next_section is not None
        else len(root_importer)
    )
    dependencies = root_importer[dependencies_start:dependencies_end]
    return _parse_importer_dependencies(dependencies)


def _parse_importer_dependencies(
    section: str,
) -> dict[str, _ImporterDependency] | None:
    lines = section.splitlines()
    values: dict[str, _ImporterDependency] = {}
    index = 2
    while index < len(lines):
        entry = lines[index]
        if not entry.startswith("      ") or not entry.endswith(":"):
            return None
        raw_name = entry[6:-1]
        name = (
            raw_name[1:-1]
            if raw_name.startswith("'") and raw_name.endswith("'")
            else raw_name
        )
        if not name or name in values or index + 2 >= len(lines):
            return None
        specifier = lines[index + 1]
        if not specifier.startswith("        specifier: "):
            return None
        requested = specifier.removeprefix("        specifier: ")
        resolution = lines[index + 2]
        if not resolution.startswith("        version: "):
            return None
        resolved = resolution.removeprefix("        version: ")
        if not requested or not resolved:
            return None
        values[name] = _ImporterDependency(requested, resolved)
        index += 3
        while index < len(lines) and lines[index].startswith("        "):
            index += 1
    return values


def _split_runner(test_runner: str) -> tuple[str, str]:
    package, separator, version = test_runner.rpartition("@")
    if not separator or not package or not version:
        raise DocumentExampleError(f"malformed test runner {test_runner!r}")
    return package, version


def _extension(language: str) -> str:
    return {"typescript": "ts", "ts": "ts", "tsx": "tsx", "mts": "mts", "cts": "cts"}[
        language
    ]


def _source_body(body: str) -> str:
    retained = [
        line
        for line in body.splitlines()
        if not line.startswith("// example:")
        and not line.startswith("// expect-diagnostic:")
        and not line.startswith("// example-id:")
        and not line.startswith("// expect-proof:")
        and not line.startswith("// reason:")
    ]
    return "\n".join(retained) + "\n"


def _validate_imports(generated: Sequence[GeneratedModule]) -> None:
    names = {module.path.stem for module in generated}
    dependencies = {
        dependency
        for module in generated
        for dependency in module.example.toolchain.dependencies
    }
    dependencies.update(
        {
            "eslint",
            "typescript",
            "typescript-eslint",
            _split_runner(generated[0].example.toolchain.test_runner)[0],
        }
        if generated
        else set()
    )
    for module in generated:
        for specifier in _import_specifiers(_source_body(module.example.body)):
            _validate_import_specifier(specifier, names, dependencies)


def _import_specifiers(source: str) -> tuple[str, ...]:
    tokens = _tokens(source)
    specifiers: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.kind != "identifier" or token.value not in {
            "import",
            "export",
            "require",
        }:
            index += 1
            continue
        if (
            token.value in {"import", "require"}
            and _token_value(tokens, index + 1) == "("
        ):
            literal = _token(tokens, index + 2)
            if (
                literal is None
                or literal.kind != "string"
                or _token_value(tokens, index + 3) != ")"
            ):
                raise DocumentExampleError(
                    f"{token.value}() requires a literal module specifier"
                )
            specifiers.append(literal.value)
            index += 4
            continue
        if token.value == "import" and _token(tokens, index + 1) is not None:
            direct = _token(tokens, index + 1)
            if direct is not None and direct.kind == "string":
                specifiers.append(direct.value)
                index += 2
                continue
        from_index = _next_from(tokens, index + 1)
        if from_index is not None:
            literal = _token(tokens, from_index + 1)
            if literal is not None and literal.kind == "string":
                specifiers.append(literal.value)
                index = from_index + 2
                continue
        index += 1
    return tuple(specifiers)


def _token(tokens: tuple[_Token, ...], index: int) -> _Token | None:
    return tokens[index] if 0 <= index < len(tokens) else None


def _token_value(tokens: tuple[_Token, ...], index: int) -> str | None:
    token = _token(tokens, index)
    return token.value if token is not None else None


def _next_from(tokens: tuple[_Token, ...], start: int) -> int | None:
    for index in range(start, len(tokens)):
        if tokens[index].kind == "identifier" and tokens[index].value == "from":
            return index
        if tokens[index].value == ";":
            return None
    return None


def _tokens(source: str) -> tuple[_Token, ...]:
    output: list[_Token] = []
    index = 0
    while index < len(source):
        character = source[index]
        following = source[index + 1] if index + 1 < len(source) else ""
        if character.isspace():
            index += 1
        elif character == "/" and following == "/":
            newline = source.find("\n", index + 2)
            index = len(source) if newline < 0 else newline + 1
        elif character == "/" and following == "*":
            closing = source.find("*/", index + 2)
            index = len(source) if closing < 0 else closing + 2
        elif character in {"'", '"'}:
            value, index = _string_token(source, index)
            output.append(_Token("string", value))
        elif character.isalpha() or character in {"_", "$"}:
            end = index + 1
            while end < len(source) and (
                source[end].isalnum() or source[end] in {"_", "$"}
            ):
                end += 1
            output.append(_Token("identifier", source[index:end]))
            index = end
        else:
            output.append(_Token("punctuation", character))
            index += 1
    return tuple(output)


def _string_token(source: str, start: int) -> tuple[str, int]:
    quote = source[start]
    value: list[str] = []
    index = start + 1
    while index < len(source):
        character = source[index]
        if character == quote:
            return "".join(value), index + 1
        if character == "\\" and index + 1 < len(source):
            value.append(source[index + 1])
            index += 2
        else:
            value.append(character)
            index += 1
    raise DocumentExampleError("unterminated string in import expression")


def _validate_import_specifier(
    specifier: str, generated_names: set[str], dependencies: set[str]
) -> None:
    if specifier.startswith("node:") or specifier in _NODE_BUILTINS:
        return
    if specifier.startswith("."):
        target = Path(specifier).name.split(".", maxsplit=1)[0]
        if target in generated_names:
            return
        raise DocumentExampleError(
            f"relative import {specifier!r} is not a generated module"
        )
    dependency = _package_root(specifier)
    if dependency not in dependencies:
        raise DocumentExampleError(f"undeclared import {specifier!r}")


def _package_root(specifier: str) -> str:
    parts = specifier.split("/")
    if specifier.startswith("@"):
        return "/".join(parts[:2])
    return parts[0]


def _require_command(command: Sequence[str]) -> None:
    if not command or shutil.which(command[0]) is None:
        rendered = " ".join(command) if command else "pnpm"
        raise DocumentExampleInfrastructureError(
            f"document example execution requires {rendered}; structural validation remains available"
        )


def _copy_toolchain(source: Path, destination: Path) -> None:
    for name in ("toolchain.json", "package.json", "pnpm-lock.yaml"):
        shutil.copy2(source / name, destination / name)


def _copy_proofs(
    document: Path, generated: Sequence[GeneratedModule], project: Path
) -> None:
    destinations: set[Path] = set()
    for module in generated:
        proof = module.example.proof
        if proof is None:
            continue
        source, relative = _proof_source(document, proof.file)
        destination = project / "proofs" / relative
        if destination in destinations:
            raise DocumentExampleError(f"duplicate proof destination {relative}")
        destinations.add(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        _validate_proof_source(destination, module, proof.test, generated)


def _proof_source(document: Path, relative_path: str) -> tuple[Path, Path]:
    relative = Path(relative_path)
    if (
        relative.is_absolute()
        or not relative.parts
        or any(part in {".", ".."} for part in relative.parts)
    ):
        raise DocumentExampleError(
            f"proof file {relative_path!r} is not a safe relative path"
        )
    proof_root = (document.parent / "proofs").resolve()
    candidate = (proof_root / relative).resolve()
    if not candidate.is_relative_to(proof_root) or not candidate.is_file():
        raise DocumentExampleError(f"proof file {relative_path!r} is unavailable")
    return candidate, relative


def _validate_proof_source(
    proof_path: Path,
    module: GeneratedModule,
    test_name: str,
    generated: Sequence[GeneratedModule],
) -> None:
    source = proof_path.read_text(encoding="utf-8")
    declared_tests = {
        match.group("name") for match in _TEST_DECLARATION_RE.finditer(source)
    }
    if test_name not in declared_tests:
        raise DocumentExampleError(
            f"proof {proof_path} does not declare test {test_name!r}"
        )
    imports = _import_specifiers(source)
    if not any(
        _proof_imports_module(specifier, module.path, proof_path, generated)
        for specifier in imports
    ):
        raise DocumentExampleError(
            f"proof {proof_path} does not import example-id {module.example.example_id!r}"
        )


def _proof_imports_module(
    specifier: str,
    module_path: Path,
    proof_path: Path,
    generated: Sequence[GeneratedModule],
) -> bool:
    if not specifier.startswith("."):
        return False
    candidate = (proof_path.parent / specifier).resolve()
    module_paths = {item.path.resolve() for item in generated}
    if candidate in module_paths:
        return candidate == module_path.resolve()
    for extension in (".ts", ".tsx", ".mts", ".cts"):
        if candidate.with_suffix(extension) in module_paths:
            return candidate.with_suffix(extension) == module_path.resolve()
    return False


def _types_option(toolchain: Toolchain) -> str:
    """Name @types/node when the toolchain pins it.

    TypeScript 6 no longer loads every installed @types package by default, so
    a toolchain that pins @types/node lists it in compilerOptions.types, as a
    project would.
    """
    if "@types/node" in toolchain.dependencies:
        return '    "types": ["node"],\n'
    return ""


def _write_configs(project: Path, toolchain: Toolchain) -> None:
    skill_root = Path(__file__).resolve().parents[1] / "skills" / "writing-typescript"
    shutil.copy2(skill_root / "eslint.baseline.mjs", project / "eslint.baseline.mjs")
    shutil.copy2(skill_root / "strict-tsconfig.json", project / "strict-tsconfig.json")
    (project / "tsconfig.json").write_text(
        """{
  "extends": "./strict-tsconfig.json",
  "compilerOptions": {
"""
        + _types_option(toolchain)
        + """    "module": "NodeNext",
    "moduleResolution": "NodeNext",
    "target": "ES2022",
    "noEmit": true
  },
  "include": ["generated/**/*", "proofs/**/*"]
}
""",
        encoding="utf-8",
    )


def pnpm_store_dir() -> Path:
    """Return the offline pnpm store that scripts/warm_pnpm_store.bash fills.

    WRITING_TYPESCRIPT_PNPM_STORE names it when set, so a scratch TMPDIR per run
    does not hide a store that survives between runs.
    """
    configured = os.environ.get("WRITING_TYPESCRIPT_PNPM_STORE")
    if configured:
        return Path(configured)
    return Path(tempfile.gettempdir()) / "writing-typescript-pnpm-store"


def _install_offline(project: Path, pnpm_command: Sequence[str]) -> None:
    store = pnpm_store_dir()
    store.mkdir(parents=True, exist_ok=True)
    result = _run(
        (
            *pnpm_command,
            "install",
            "--offline",
            "--frozen-lockfile",
            "--store-dir",
            str(store),
        ),
        project,
    )
    if result.returncode != 0:
        output = result.stdout + result.stderr
        if _offline_cache_miss(output):
            raise DocumentExampleOfflineCacheMissError(
                "pnpm offline cache is unavailable; structural and hash validation completed\n"
                + output
            )
        raise DocumentExampleError("pnpm offline install failed\n" + output)


def _offline_cache_miss(output: str) -> bool:
    return (
        "ERR_PNPM_NO_OFFLINE_META" in output or "ERR_PNPM_NO_OFFLINE_TARBALL" in output
    )


def _run_gates(
    project: Path, generated: Sequence[GeneratedModule], pnpm_command: Sequence[str]
) -> None:
    for module in generated:
        tsconfig = _write_module_tsconfig(project, module)
        tsc = _run(
            (
                *pnpm_command,
                "exec",
                "tsc",
                "--noEmit",
                "--project",
                str(tsconfig.relative_to(project)),
            ),
            project,
        )
        eslint = _run(
            (
                *pnpm_command,
                "exec",
                "eslint",
                "--format",
                "json",
                "--config",
                "eslint.baseline.mjs",
                str(module.path.relative_to(project)),
            ),
            project,
        )
        target = module.path.relative_to(project)
        tsc_actual = expected_diagnostics(tsc, "tsc")
        target_tsc = tsc_diagnostics_for(tsc, target)
        eslint_actual = expected_diagnostics(eslint, "eslint")
        target_eslint = eslint_diagnostics_for(eslint, target)
        if tsc_actual != target_tsc or eslint_actual != target_eslint:
            raise DocumentExampleError(
                f"unrelated gate diagnostics for {module.path}\n"
                f"{tsc.stdout}{tsc.stderr}{eslint.stdout}{eslint.stderr}"
            )
        actual = target_tsc | target_eslint
        if module.example.kind == "bad-gate":
            diagnostic = module.example.diagnostic
            if diagnostic is None:
                raise DocumentExampleError(f"missing diagnostic for {module.path}")
            validate_expected_diagnostic(diagnostic, actual)
        elif actual:
            raise DocumentExampleError(
                f"unexpected diagnostics: {', '.join(sorted(actual))}"
            )
        elif tsc.returncode != 0 or eslint.returncode != 0:
            raise DocumentExampleError(
                f"gate command failed without a diagnostic for {module.path}"
            )


def _write_module_tsconfig(project: Path, module: GeneratedModule) -> Path:
    filename = f"tsconfig-{module.path.stem}.json"
    tsconfig = project / filename
    source = str(module.path.relative_to(project))
    tsconfig.write_text(
        "{\n"
        '  "extends": "./strict-tsconfig.json",\n'
        '  "compilerOptions": {\n'
        + _types_option(module.example.toolchain)
        + '    "module": "NodeNext",\n'
        '    "moduleResolution": "NodeNext",\n'
        '    "target": "ES2022",\n'
        '    "noEmit": true\n'
        "  },\n"
        f'  "include": ["{source}"]\n'
        "}\n",
        encoding="utf-8",
    )
    return tsconfig


def _run_behavior_proofs(
    project: Path, generated: Sequence[GeneratedModule], pnpm_command: Sequence[str]
) -> None:
    for module in generated:
        proof = module.example.proof
        if proof is None:
            continue
        runner, _ = _split_runner(module.example.toolchain.test_runner)
        report = project / f"vitest-{module.path.stem}.json"
        result = _run(
            (
                *pnpm_command,
                "exec",
                runner,
                "run",
                str(Path("proofs") / proof.file),
                "--testNamePattern",
                f"^{re.escape(proof.test)}$",
                "--reporter=json",
                "--outputFile",
                str(report.relative_to(project)),
            ),
            project,
        )
        if result.returncode == 0:
            raise DocumentExampleError(
                f"proof for example-id {module.example.example_id!r} passed unexpectedly"
            )
        if not _vitest_report_has_failed_test(report, proof.test):
            raise DocumentExampleError(
                f"proof for example-id {module.example.example_id!r} did not report its declared test as failed"
            )


def _run_runtime_examples(
    project: Path,
    generated: Sequence[GeneratedModule],
    pnpm_command: Sequence[str],
    example_numbers: Sequence[int],
) -> None:
    by_number = {
        int(module.path.stem.removeprefix("example-")): module for module in generated
    }
    for number in example_numbers:
        module = by_number.get(number)
        if module is None or module.example.kind != "good":
            raise DocumentExampleError(
                f"runtime example {number} must identify a generated good example"
            )
        runtime_test = module.path.with_name(f"runtime-example-{number}.test.ts")
        shutil.copy2(module.path, runtime_test)
        runner, _ = _split_runner(module.example.toolchain.test_runner)
        result = _run(
            (
                *pnpm_command,
                "exec",
                runner,
                "run",
                str(runtime_test.relative_to(project)),
            ),
            project,
        )
        if result.returncode != 0:
            raise DocumentExampleError(
                f"runtime example {number} failed\n{result.stdout}{result.stderr}"
            )


def _vitest_report_has_failed_test(report: Path, test_name: str) -> bool:
    try:
        payload: object = json.loads(
            report.read_text(encoding="utf-8"), object_hook=_typed_json_object
        )
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(payload, _JsonObject):
        return False
    for result in _json_object_list(payload.values.get("testResults")):
        for assertion in _json_object_list(result.values.get("assertionResults")):
            if (
                assertion.values.get("title") == test_name
                and assertion.values.get("status") == "failed"
            ):
                return True
    return False


def _typed_json_object(value: dict[str, object]) -> _JsonObject:
    return _JsonObject(value)


def _is_object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _json_object_list(value: object) -> tuple[_JsonObject, ...]:
    if not _is_object_list(value):
        return ()
    return tuple(item for item in value if isinstance(item, _JsonObject))


def _run(command: Sequence[str], cwd: Path) -> CommandResult:
    completed = subprocess.run(
        command,
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
    )
    return CommandResult(
        command=tuple(command),
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )
