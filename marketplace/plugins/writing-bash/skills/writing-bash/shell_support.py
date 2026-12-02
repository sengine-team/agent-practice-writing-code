# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/shell_support.py.tmpl
# Regenerate with: just hooks
"""Static shell-file classification shared by the shell language plugins.

This helper reads candidate text and Git metadata but never executes, sources,
or otherwise evaluates a candidate file.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import TypeGuard

_CONFIG_NAME = "shell-conventions.toml"
_DIALECTS = frozenset({"bash", "posix", "bats", "ignore"})
_GATE_KEYS = frozenset({"syntax", "format", "lint", "test"})
_SHELLCHECK = re.compile(
    r"^\s*#\s*shellcheck\s+shell\s*=\s*([A-Za-z0-9_-]+)", re.MULTILINE
)


@dataclass(frozen=True)
class Classification:
    """The static classification of one root-relative shell candidate."""

    path: str
    dialect: str
    reason: str


@dataclass(frozen=True)
class GateConfig:
    """Optional project-owned commands for one shell dialect."""

    syntax: str | None = None
    format: str | None = None
    lint: str | None = None
    test: str | None = None


@dataclass(frozen=True)
class StrictOverride:
    """An exact-path replacement for the default strict-mode options."""

    path: str
    required_options: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class ShellConfig:
    """The supported contents of one ``shell-conventions.toml`` file."""

    files: tuple[tuple[str, str], ...] = ()
    bash_minimum_version: str | None = None
    bash_libraries: tuple[str, ...] = ()
    bash_gate: GateConfig = GateConfig()
    posix_standard: str | None = None
    posix_shells: tuple[str, ...] = ()
    posix_libraries: tuple[str, ...] = ()
    posix_tests: tuple[tuple[str, str], ...] = ()
    posix_gate: GateConfig = GateConfig()
    strict_overrides: tuple[StrictOverride, ...] = ()


def _relative_path(root: Path, path: Path) -> tuple[Path, str] | None:
    root_resolved = root.resolve()
    project_root = _project_root(root_resolved)
    candidate = path if path.is_absolute() else root_resolved / path
    lexical = Path(os.path.normpath(os.fspath(candidate)))
    display = os.fspath(path)
    try:
        relative = lexical.relative_to(project_root)
    except ValueError:
        return None
    return lexical, relative.as_posix() if relative.as_posix() else display


def _valid_relative_path(path: str, *, field: str) -> str:
    candidate = Path(path)
    if not path or candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"{field} must be an exact root-relative path: {path!r}")
    if any(character in path for character in "*?["):
        raise ValueError(f"{field} must not contain a glob: {path!r}")
    return candidate.as_posix()


def _string(value: object, *, field: str, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ValueError(f"{field} must be a nonempty string")
    return value


def _string_list(value: object, *, field: str) -> tuple[str, ...]:
    if not _is_object_list(value):
        raise ValueError(f"{field} must be an array of strings")
    result = tuple(_string(item, field=field) for item in value)
    if len(set(result)) != len(result):
        raise ValueError(f"{field} must not contain duplicate values")
    return result


def _table(value: object, *, field: str) -> dict[str, object]:
    if not _is_object_table(value):
        raise ValueError(f"{field} must be a table")
    return value


def _is_object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _is_object_table(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def _parse_gate(value: object, *, field: str) -> GateConfig:
    table = _table(value, field=field)
    unknown = set(table).difference(_GATE_KEYS)
    if unknown:
        raise ValueError(f"{field} contains unsupported keys: {sorted(unknown)}")
    return GateConfig(
        syntax=_optional_command(table, "syntax", field),
        format=_optional_command(table, "format", field),
        lint=_optional_command(table, "lint", field),
        test=_optional_command(table, "test", field),
    )


def _optional_command(table: dict[str, object], key: str, field: str) -> str | None:
    value = table.get(key)
    if value is None:
        return None
    return _string(value, field=f"{field}.{key}")


def _parse_config(data: dict[str, object]) -> ShellConfig:
    allowed = {"files", "bash", "posix", "strict_overrides"}
    unknown = set(data).difference(allowed)
    if unknown:
        raise ValueError(
            f"shell-conventions.toml contains unsupported tables: {sorted(unknown)}"
        )

    file_rules: list[tuple[str, str]] = []
    if "files" in data:
        for path, dialect in _table(data["files"], field="files").items():
            normalized = _valid_relative_path(path, field="files key")
            if not isinstance(dialect, str) or dialect not in _DIALECTS:
                raise ValueError(f"files[{path!r}] must be one of {sorted(_DIALECTS)}")
            file_rules.append((normalized, dialect))

    bash = _table(data.get("bash", {}), field="bash")
    bash_unknown = set(bash).difference({"minimum_version", "libraries", "gate"})
    if bash_unknown:
        raise ValueError(f"bash contains unsupported keys: {sorted(bash_unknown)}")
    bash_libraries = tuple(
        _valid_relative_path(path, field="bash.libraries")
        for path in _string_list(bash.get("libraries", []), field="bash.libraries")
    )

    posix = _table(data.get("posix", {}), field="posix")
    posix_unknown = set(posix).difference(
        {"standard", "shells", "libraries", "tests", "gate"}
    )
    if posix_unknown:
        raise ValueError(f"posix contains unsupported keys: {sorted(posix_unknown)}")
    posix_libraries = tuple(
        _valid_relative_path(path, field="posix.libraries")
        for path in _string_list(posix.get("libraries", []), field="posix.libraries")
    )
    posix_shells = _string_list(posix.get("shells", []), field="posix.shells")
    posix_tests: list[tuple[str, str]] = []
    if "tests" in posix:
        for target, recipe in _table(posix["tests"], field="posix.tests").items():
            target_name = _string(target, field="posix.tests target")
            if posix_shells and target_name not in posix_shells:
                raise ValueError(
                    f"posix.tests target is not configured in posix.shells: {target_name}"
                )
            posix_tests.append(
                (target_name, _string(recipe, field=f"posix.tests.{target_name}"))
            )

    overrides: list[StrictOverride] = []
    if "strict_overrides" in data:
        for path, raw_override in _table(
            data["strict_overrides"], field="strict_overrides"
        ).items():
            normalized = _valid_relative_path(path, field="strict_overrides key")
            override = _table(raw_override, field=f"strict_overrides.{normalized}")
            if set(override).difference({"required_options", "reason"}):
                raise ValueError(
                    f"strict_overrides.{normalized} contains unsupported keys"
                )
            options = _string_list(
                override.get("required_options"),
                field=f"strict_overrides.{normalized}.required_options",
            )
            if not set(options).issubset({"e", "u", "pipefail"}):
                raise ValueError(
                    f"strict_overrides.{normalized} has unsupported options"
                )
            overrides.append(
                StrictOverride(
                    path=normalized,
                    required_options=options,
                    reason=_string(
                        override.get("reason"),
                        field=f"strict_overrides.{normalized}.reason",
                    ),
                )
            )

    config = ShellConfig(
        files=tuple(file_rules),
        bash_minimum_version=(
            _string(bash["minimum_version"], field="bash.minimum_version")
            if "minimum_version" in bash
            else None
        ),
        bash_libraries=bash_libraries,
        bash_gate=_parse_gate(bash["gate"], field="bash.gate")
        if "gate" in bash
        else GateConfig(),
        posix_standard=(
            _string(posix["standard"], field="posix.standard")
            if "standard" in posix
            else None
        ),
        posix_shells=posix_shells,
        posix_libraries=posix_libraries,
        posix_tests=tuple(posix_tests),
        posix_gate=(
            _parse_gate(posix["gate"], field="posix.gate")
            if "gate" in posix
            else GateConfig()
        ),
        strict_overrides=tuple(overrides),
    )
    _validate_config_relationships(config)
    return config


def _validate_config_relationships(config: ShellConfig) -> None:
    file_rules = dict(config.files)
    bash_libraries = set(config.bash_libraries)
    posix_libraries = set(config.posix_libraries)
    shared_libraries = bash_libraries.intersection(posix_libraries)
    if shared_libraries:
        raise ValueError(
            f"library appears in both Bash and POSIX declarations: {sorted(shared_libraries)}"
        )
    for path in bash_libraries:
        configured = file_rules.get(path)
        if configured is not None and configured != "bash":
            raise ValueError(f"Bash library conflicts with files declaration: {path}")
    for path in posix_libraries:
        configured = file_rules.get(path)
        if configured is not None and configured != "posix":
            raise ValueError(f"POSIX library conflicts with files declaration: {path}")
    for override in config.strict_overrides:
        if override.path in bash_libraries or override.path in posix_libraries:
            raise ValueError(
                f"strict override cannot apply to a library: {override.path}"
            )
        configured = file_rules.get(override.path)
        if configured == "bats":
            raise ValueError(f"strict override cannot apply to Bats: {override.path}")
        if configured == "ignore":
            raise ValueError(
                f"strict override cannot apply to ignored file: {override.path}"
            )
        allowed = {"e", "u"} if configured == "posix" else {"e", "u", "pipefail"}
        if not set(override.required_options).issubset(allowed):
            raise ValueError(
                f"strict override has invalid options for {configured}: {override.path}"
            )


def _git_root(root: Path) -> Path | None:
    result = subprocess.run(
        ["git", "-C", os.fspath(root), "rev-parse", "--show-toplevel"],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return Path(os.fsdecode(result.stdout).strip()).resolve()


def _project_root(root: Path) -> Path:
    return _git_root(root) or root.resolve()


def _validate_strict_overrides(root: Path, config: ShellConfig) -> None:
    project_root = _project_root(root)
    for override in config.strict_overrides:
        result = classify_file(project_root, project_root / override.path, config)
        if result.dialect not in {"bash", "posix"}:
            raise ValueError(
                f"strict override must target a resolved executable shell file: {override.path}"
            )
        allowed = {"e", "u"} if result.dialect == "posix" else {"e", "u", "pipefail"}
        if not set(override.required_options).issubset(allowed):
            raise ValueError(
                f"strict override has invalid options for {result.dialect}: {override.path}"
            )


def load_config(root: Path) -> ShellConfig:
    """Load the nearest shell configuration up to the Git root, without merging."""
    root_resolved = root.resolve()
    if not root_resolved.is_dir():
        raise ValueError(f"shell root is not a directory: {root}")
    boundary = _git_root(root_resolved) or root_resolved
    current = root_resolved
    while True:
        candidate = current / _CONFIG_NAME
        if candidate.is_file():
            try:
                with candidate.open("rb") as handle:
                    data: object = tomllib.load(handle)
            except tomllib.TOMLDecodeError as error:
                raise ValueError(f"invalid {candidate}: {error}") from error
            config = _parse_config(_table(data, field=_CONFIG_NAME))
            _validate_strict_overrides(root_resolved, config)
            return config
        if current == boundary or current.parent == current:
            return ShellConfig()
        current = current.parent


def _shell_from_shebang(line: str) -> tuple[str, str] | None:
    if not line.startswith("#!"):
        return None
    try:
        words = shlex.split(line[2:].strip())
    except ValueError:
        return None
    if not words:
        return None
    program = Path(words[0]).name
    if program == "env":
        words = _env_command(words[1:])
        if not words:
            return None
        program = Path(words[0]).name
    return _dialect_for_program(program)


def _env_command(words: list[str]) -> list[str]:
    if not words:
        return []
    if words[0] == "-S":
        return words[1:]
    while words and (words[0].startswith("-") or "=" in words[0]):
        if words[0] == "--":
            return words[1:]
        words = words[1:]
    return words


def _dialect_for_program(program: str) -> tuple[str, str]:
    if program == "bash":
        return "bash", "recognized Bash shebang"
    if program in {"sh", "dash", "ash"}:
        return "posix", "recognized POSIX shebang"
    if program == "bats":
        return "bats", "recognized Bats shebang"
    return "other", f"unsupported shell shebang: {program}"


def _directive_dialect(text: str) -> tuple[str, str] | None:
    # Only the initial blank/comment header is metadata. Once code begins,
    # directives can be quoted strings, heredoc data, or examples in documents.
    for line in text.splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            break
        match = _SHELLCHECK.match(line)
        if match is not None:
            dialect, reason = _dialect_for_program(match.group(1))
            if dialect == "other":
                return dialect, reason.replace("shebang", "ShellCheck directive")
            return dialect, f"recognized {dialect} ShellCheck directive"
    return None


def _static_classification(relative_path: str, content: str) -> Classification:
    shebang = _shell_from_shebang(content.split("\n", maxsplit=1)[0])
    # A directive alone identifies shell candidates, not arbitrary source/docs.
    # Explicit [files] entries and actual shell shebangs remain authoritative.
    suffix = Path(relative_path).suffix
    eligible = suffix in {"", ".sh", ".bash", ".bats"} or (
        shebang is not None and shebang[0] in {"bash", "posix", "bats"}
    )
    directive = _directive_dialect(content) if eligible else None
    if shebang is not None and directive is not None and shebang[0] != directive[0]:
        return Classification(
            relative_path, "unknown", "conflicting shebang and ShellCheck directive"
        )
    if shebang is not None:
        return Classification(relative_path, *shebang)
    if directive is not None:
        return Classification(relative_path, *directive)
    if relative_path.endswith(".bash"):
        return Classification(relative_path, "bash", "Bash suffix")
    if relative_path.endswith(".bats"):
        return Classification(relative_path, "bats", "Bats suffix")
    if relative_path.endswith(".sh"):
        return Classification(
            relative_path, "unknown", "ambiguous .sh suffix without shell evidence"
        )
    return Classification(relative_path, "unknown", "no static shell evidence")


def classify_file(root: Path, path: Path, config: ShellConfig) -> Classification:
    """Classify *path* from static evidence, without running the candidate."""
    relative = _relative_path(root, path)
    display = path.as_posix()
    if relative is None:
        return Classification(display, "other", "path escapes root")
    candidate, relative_path = relative
    if not candidate.exists():
        return Classification(relative_path, "other", "path does not exist")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(_project_root(root))
    except (OSError, ValueError):
        return Classification(relative_path, "other", "path escapes root")

    file_rules = dict(config.files)
    configured = file_rules.get(relative_path)
    if configured is not None:
        dialect = "other" if configured == "ignore" else configured
        return Classification(relative_path, dialect, "configured files entry")
    try:
        with resolved.open("rb") as handle:
            content = handle.read(65_536).decode("utf-8", errors="replace")
    except OSError:
        return Classification(relative_path, "other", "candidate is unreadable")
    evidence = _static_classification(relative_path, content)
    bash_library = relative_path in config.bash_libraries
    posix_library = relative_path in config.posix_libraries
    if bash_library and posix_library:
        return Classification(
            relative_path, "unknown", "conflicting library declarations"
        )
    if bash_library or posix_library:
        library_dialect = "bash" if bash_library else "posix"
        if evidence.dialect == "unknown":
            if evidence.reason in {
                "ambiguous .sh suffix without shell evidence",
                "no static shell evidence",
            }:
                return Classification(
                    relative_path,
                    library_dialect,
                    f"configured {library_dialect.title()} library",
                )
            return evidence
        if evidence.dialect != library_dialect:
            return Classification(
                relative_path,
                "unknown",
                "library declaration conflicts with static shell evidence",
            )
        return evidence
    return evidence


def discover_files(root: Path) -> list[Path]:
    """Return tracked plus nonignored untracked files without walking the tree."""
    lookup_root = root.resolve()
    root_resolved = _project_root(lookup_root)
    git_root = _git_root(root_resolved)
    if git_root is None:
        return []
    result = subprocess.run(
        [
            "git",
            "-C",
            os.fspath(root_resolved),
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
        ],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return []
    config = load_config(lookup_root)
    files: list[Path] = []
    for raw_path in result.stdout.split(b"\0"):
        if not raw_path:
            continue
        path = root_resolved / os.fsdecode(raw_path)
        try:
            path.resolve(strict=False).relative_to(root_resolved)
        except ValueError:
            continue
        classification = classify_file(root_resolved, path, config)
        if (
            classification.reason != "no static shell evidence"
            and classification.dialect != "other"
        ):
            files.append(path)
    return files
