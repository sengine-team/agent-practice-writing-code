# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/shell_config.py.tmpl
# Regenerate with: just hooks
"""The settings a project keeps in shell-conventions.toml, and their rules."""

from __future__ import annotations

from dataclasses import dataclass

from shell_values import (
    optional_string,
    string,
    string_list,
    table,
    valid_relative_path,
)

_DIALECTS = frozenset({"bash", "posix", "bats", "ignore"})
_GATE_KEYS = frozenset({"syntax", "format", "lint", "test"})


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


def parse_config(data: dict[str, object]) -> ShellConfig:
    """Read every table in file order and reject settings that contradict each other."""
    unknown = set(data).difference({"files", "bash", "posix", "strict_overrides"})
    if unknown:
        raise ValueError(
            f"shell-conventions.toml contains unsupported tables: {sorted(unknown)}"
        )
    files = _file_rules(data)
    bash = _section(data, "bash", {"minimum_version", "libraries", "gate"})
    bash_libraries = _libraries(bash, "bash")
    posix = _section(
        data, "posix", {"standard", "shells", "libraries", "tests", "gate"}
    )
    posix_libraries = _libraries(posix, "posix")
    posix_shells = string_list(posix.get("shells", []), field="posix.shells")
    config = ShellConfig(
        files=files,
        bash_libraries=bash_libraries,
        posix_shells=posix_shells,
        posix_libraries=posix_libraries,
        posix_tests=_posix_tests(posix, posix_shells),
        strict_overrides=_strict_overrides(data),
        bash_minimum_version=optional_string(bash, "minimum_version", "bash"),
        bash_gate=_gate(bash, "bash"),
        posix_standard=optional_string(posix, "standard", "posix"),
        posix_gate=_gate(posix, "posix"),
    )
    _check_libraries(config)
    _check_overrides(config)
    return config


def _file_rules(data: dict[str, object]) -> tuple[tuple[str, str], ...]:
    rules: list[tuple[str, str]] = []
    for path, dialect in table(data.get("files", {}), field="files").items():
        normalized = valid_relative_path(path, field="files key")
        if not isinstance(dialect, str) or dialect not in _DIALECTS:
            raise ValueError(f"files[{path!r}] must be one of {sorted(_DIALECTS)}")
        rules.append((normalized, dialect))
    return tuple(rules)


def _section(data: dict[str, object], name: str, keys: set[str]) -> dict[str, object]:
    section = table(data.get(name, {}), field=name)
    unknown = set(section).difference(keys)
    if unknown:
        raise ValueError(f"{name} contains unsupported keys: {sorted(unknown)}")
    return section


def _libraries(section: dict[str, object], name: str) -> tuple[str, ...]:
    field = f"{name}.libraries"
    return tuple(
        valid_relative_path(path, field=field)
        for path in string_list(section.get("libraries", []), field=field)
    )


def _posix_tests(
    posix: dict[str, object], shells: tuple[str, ...]
) -> tuple[tuple[str, str], ...]:
    tests: list[tuple[str, str]] = []
    for target, recipe in table(posix.get("tests", {}), field="posix.tests").items():
        name = string(target, field="posix.tests target")
        if shells and name not in shells:
            raise ValueError(
                f"posix.tests target is not configured in posix.shells: {name}"
            )
        tests.append((name, string(recipe, field=f"posix.tests.{name}")))
    return tuple(tests)


def _gate(section: dict[str, object], name: str) -> GateConfig:
    if "gate" not in section:
        return GateConfig()
    field = f"{name}.gate"
    gate = table(section["gate"], field=field)
    unknown = set(gate).difference(_GATE_KEYS)
    if unknown:
        raise ValueError(f"{field} contains unsupported keys: {sorted(unknown)}")
    return GateConfig(
        syntax=optional_string(gate, "syntax", field),
        format=optional_string(gate, "format", field),
        lint=optional_string(gate, "lint", field),
        test=optional_string(gate, "test", field),
    )


def _strict_overrides(data: dict[str, object]) -> tuple[StrictOverride, ...]:
    raw = table(data.get("strict_overrides", {}), field="strict_overrides")
    return tuple(_strict_override(path, value) for path, value in raw.items())


def _strict_override(path: str, value: object) -> StrictOverride:
    normalized = valid_relative_path(path, field="strict_overrides key")
    field = f"strict_overrides.{normalized}"
    override = table(value, field=field)
    if set(override).difference({"required_options", "reason"}):
        raise ValueError(f"{field} contains unsupported keys")
    options = string_list(
        override.get("required_options"), field=f"{field}.required_options"
    )
    if not set(options).issubset({"e", "u", "pipefail"}):
        raise ValueError(f"{field} has unsupported options")
    reason = string(override.get("reason"), field=f"{field}.reason")
    return StrictOverride(path=normalized, required_options=options, reason=reason)


def _check_libraries(config: ShellConfig) -> None:
    file_rules = dict(config.files)
    shared = set(config.bash_libraries).intersection(config.posix_libraries)
    if shared:
        raise ValueError(
            f"library appears in both Bash and POSIX declarations: {sorted(shared)}"
        )
    for path in config.bash_libraries:
        if file_rules.get(path, "bash") != "bash":
            raise ValueError(f"Bash library conflicts with files declaration: {path}")
    for path in config.posix_libraries:
        if file_rules.get(path, "posix") != "posix":
            raise ValueError(f"POSIX library conflicts with files declaration: {path}")


def _check_overrides(config: ShellConfig) -> None:
    file_rules = dict(config.files)
    libraries = {*config.bash_libraries, *config.posix_libraries}
    no_override = {
        "bats": "strict override cannot apply to Bats",
        "ignore": "strict override cannot apply to ignored file",
    }
    for override in config.strict_overrides:
        if override.path in libraries:
            raise ValueError(
                f"strict override cannot apply to a library: {override.path}"
            )
        configured = file_rules.get(override.path)
        if configured in no_override:
            raise ValueError(f"{no_override[configured]}: {override.path}")
        check_override_options(override, configured)


def check_override_options(override: StrictOverride, dialect: str | None) -> None:
    """Reject an option that the file's dialect does not have."""
    allowed = {"e", "u"} if dialect == "posix" else {"e", "u", "pipefail"}
    if not set(override.required_options).issubset(allowed):
        raise ValueError(
            f"strict override has invalid options for {dialect}: {override.path}"
        )
