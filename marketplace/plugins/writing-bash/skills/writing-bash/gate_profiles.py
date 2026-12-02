# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/gate_profiles.py.tmpl
# Regenerate with: just hooks
"""Language profiles, runner records and the shared TOML helpers of the gate resolver.

Imported by gate_discovery.py and its sibling modules; it runs nothing itself.
"""

from __future__ import annotations

import re
import shutil
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

try:
    import tomllib
except ImportError:
    print("gate_discovery: needs python 3.11+ for tomllib", file=sys.stderr)
    sys.exit(4)

ALIASES: dict[str, tuple[str, ...]] = {
    "syntax": ("syntax", "syntax-check", "check-syntax"),
    "lint": ("lint",),
    "typecheck": ("typecheck", "type-check", "types"),
    "test": ("test", "tests"),
    "format": ("format", "fmt"),
    "gate": ("gate", "check"),
}
JUSTFILES = ("justfile", "Justfile", ".justfile")
TASKFILES = ("Taskfile.yml", "Taskfile.yaml", "taskfile.yml", "taskfile.yaml")
MISE_CONFIGS = (
    "mise.toml",
    ".mise.toml",
    "mise/config.toml",
    ".mise/config.toml",
    ".config/mise.toml",
)
MISE_TASK_DIRS = ("mise-tasks", ".mise/tasks", "mise/tasks", ".config/mise/tasks")
GENERIC_KEYS = ("format", "lint", "typecheck", "test")
LEGACY_KEYS = ("format_script", "lint_script", "typecheck_script", "test_script")
SCRIPT_DIRS = ("scripts", "bin", "tools")
SCRIPT_ROLE = re.compile(
    r"^(?:run[-_])?(lint|typecheck|type[-_]check|types|tests?|format|fmt|check|gate|ci)"
    r"(?:[-_]all)?$"
)
SHELL_SCRIPT_ROLE = re.compile(
    r"^(?:run[-_])?(syntax|syntax-check|check-syntax|format-check|check-format|"
    r"shfmt-check|fmt-check|lint|tests?|check|gate|ci)(?:[-_]all)?$"
)
CI_FILES = (
    ".gitlab-ci.yml",
    ".circleci/config.yml",
    "azure-pipelines.yml",
    ".travis.yml",
    "bitbucket-pipelines.yml",
    "Jenkinsfile",
    ".buildkite/pipeline.yml",
    ".drone.yml",
    "appveyor.yml",
)
DOC_FILES = (
    "README.md",
    "README.rst",
    "CONTRIBUTING.md",
    "docs/CONTRIBUTING.md",
    "DEVELOPMENT.md",
    "docs/development.md",
)
MAX_CI = 12
MAX_DOC = 6


@dataclass(frozen=True)
class Runner:
    """A task runner found in the project and the tasks it can run with no arguments."""

    label: str
    where: str
    exe: str | None
    names: frozenset[str]
    command: Callable[[str], str]
    # Commands the runner built itself (the CMake preset runner); `pick` is bypassed for them.
    prebuilt: Mapping[str, str] | None = None


@dataclass(frozen=True)
class LangProfile:
    """What differs between the languages that share this resolver."""

    conventions_file: str
    required_roles: tuple[str, ...]
    print_order: tuple[str, ...]
    format_label: str
    command_words: str
    native_runners: tuple[str, ...]
    # CMake projects: skip a CMake-generated Makefile, refuse a bare `format` or `fmt` target,
    # read CMakePresets.json, and accept preset names in [gate].
    cmake_aware: bool = False
    # Recipe names accepted for the format role; None means ALIASES["format"].
    format_names: tuple[str, ...] | None = None

    @property
    def needs_typecheck(self) -> bool:
        return "typecheck" in self.required_roles


_BASE_WORDS = (
    r"lint|ruff|mypy|pyright|basedpyright|pytest|tox|nox|tsc|eslint|vitest|jest|"
    r"clippy|cargo (?:test|fmt|clippy|nextest)|typecheck|type-check|make |just |"
    r"(?:npm|pnpm|yarn|bun) (?:run )?(?:test|lint|typecheck|type-check)"
)
_GENERIC_ROLES = ("lint", "typecheck", "test")
_GENERIC_ORDER = ("lint", "format", "typecheck", "test")
PROFILES: dict[str, LangProfile] = {
    "bash": LangProfile(
        "shell-conventions.toml",
        ("syntax", "lint", "test"),
        ("syntax", "format", "lint", "test"),
        "format",
        r"shellcheck|shfmt|bats|bash -n|make |just |lint|test|check",
        (),
        format_names=("format-check", "check-format", "shfmt-check", "fmt-check"),
    ),
    "posix": LangProfile(
        "shell-conventions.toml",
        ("syntax", "lint", "test"),
        ("syntax", "format", "lint", "test"),
        "format",
        r"shellcheck|shfmt|shellspec|dash -n|ash -n|make |just |lint|test|check",
        (),
        format_names=("format-check", "check-format", "shfmt-check", "fmt-check"),
    ),
    "python": LangProfile(
        "python-conventions.toml",
        _GENERIC_ROLES,
        _GENERIC_ORDER,
        "format",
        _BASE_WORDS,
        ("nox", "tox", "poe", "hatch", "pdm"),
    ),
    "rust": LangProfile(
        "rust-conventions.toml",
        ("lint", "test"),
        ("format", "lint", "test"),
        "fmt",
        _BASE_WORDS,
        ("cargo-alias", "xtask"),
    ),
    "typescript": LangProfile(
        "typescript-conventions.toml",
        _GENERIC_ROLES,
        _GENERIC_ORDER,
        "format",
        _BASE_WORDS,
        (),
    ),
    "cpp": LangProfile(
        "cpp-conventions.toml",
        ("lint", "test"),
        ("format", "lint", "test"),
        "format",
        _BASE_WORDS + r"|clang-tidy|clang-format|ctest|cmake --build",
        ("cmake-preset",),
        cmake_aware=True,
        format_names=(
            "format-check",
            "check-format",
            "clang-format-check",
            "fmt-check",
        ),
    ),
}
CONVENTIONS = {lang: profile.conventions_file for lang, profile in PROFILES.items()}


def command_words(lang: str) -> re.Pattern[str]:
    """The words that mark a CI or README line as a gate command for this language."""
    return re.compile(rf"\b({PROFILES[lang].command_words})", re.IGNORECASE)


@dataclass
class Result:
    source: str = "none"
    commands: dict[str, str] | None = None
    notes: list[str] | None = None
    candidates: list[str] | None = None
    ask: str = ""


class ExplicitError(Exception):
    """The explicit declaration is present but unusable."""


def role_names(role: str, lang: str) -> tuple[str, ...]:
    """The recipe names that fill *role* for this language."""
    names = PROFILES[lang].format_names
    return names if role == "format" and names is not None else ALIASES[role]


def find(runner: Runner, role: str, lang: str) -> str | None:
    return next((name for name in role_names(role, lang) if name in runner.names), None)


def _pick_shell(runner: Runner, lang: str) -> dict[str, str] | None:
    commands: dict[str, str] = {}
    for role in PROFILES[lang].required_roles:
        name = find(runner, role, lang)
        if name is None:
            return None
        commands[role] = runner.command(name)
    fmt = find(runner, "format", lang)
    if fmt is not None:
        commands["format"] = runner.command(fmt)
    return commands


def _pick_checked(runner: Runner, lang: str) -> dict[str, str] | None:
    commands: dict[str, str] = {}
    fmt = find(runner, "format", lang)
    if fmt is not None:
        commands["format"] = runner.command(fmt)
    needs_typecheck = PROFILES[lang].needs_typecheck
    roles = ("lint", "typecheck", "test") if needs_typecheck else ("lint", "test")
    for role in roles:
        name = find(runner, role, lang)
        if name is None:
            return None
        commands[role] = runner.command(name)
    return commands


def pick(runner: Runner, lang: str) -> dict[str, str] | None:
    """Commands from a runner that defines the full set for this language."""
    if runner.prebuilt is not None:
        return dict(runner.prebuilt)
    if lang in {"bash", "posix"}:
        return _pick_shell(runner, lang)
    return _pick_checked(runner, lang)


def pick_gate(
    runner: Runner, lang: str, aliases: tuple[str, ...]
) -> dict[str, str] | None:
    """A single gate recipe stands in for the typecheck step (only when it is required)."""
    if lang in {"bash", "posix"}:
        name = next((alias for alias in aliases if alias in runner.names), None)
        return None if name is None else {"test": runner.command(name)}
    if not PROFILES[lang].needs_typecheck:
        return None
    name = next((alias for alias in aliases if alias in runner.names), None)
    return None if name is None else {"typecheck": runner.command(name)}


def exe_missing(runner: Runner) -> bool:
    return runner.exe is not None and shutil.which(runner.exe) is None


def read_toml(path: Path) -> dict[str, object]:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def as_table(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    items = cast("dict[object, object]", value)
    return {str(key): item for key, item in items.items()}


def explicit_gate(path: Path) -> dict[str, object]:
    try:
        with path.open("rb") as handle:
            declaration = tomllib.load(handle)
    except (OSError, ValueError) as error:
        raise ExplicitError(f"cannot read {path}: {error}") from error
    return as_table(declaration.get("gate"))


def find_conventions(root: Path, lang: str) -> Path | None:
    cursor = root.resolve()
    while True:
        candidate = cursor / CONVENTIONS[lang]
        if candidate.is_file():
            return candidate
        if (cursor / ".git").exists() or cursor.parent == cursor:
            return None
        cursor = cursor.parent
