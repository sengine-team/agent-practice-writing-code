# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/gate_discovery.py.tmpl
# Regenerate with: make hooks
"""Find a project's lint, typecheck and test commands without running anything.

usage: gate_discovery.py --lang python|rust|typescript|cpp|bash|posix --root <dir>
                         [--stage explicit|runners|custom|all] [--style padded|plain]
                         [--legacy-present]

One resolver shared by the python, rust, typescript and cpp
plugins. It reads files and never runs a project command. The order, first match wins:

  1. explicit   `[gate]` in <lang>-conventions.toml, at the root or a parent up to the git root
  2. runners    Makefile, justfile, mise, Taskfile, then the language's own runner
  3. custom     scripts named like check/lint/test, CI steps, README commands
  (the plugin's generic defaults follow, and the calling script prints them)

stdout is `key: value` lines:
    source: <explicit|makefile|justfile|mise|task|nox|tox|poe|hatch|pdm|cargo-alias|xtask|script|none>
    format: / fmt: / lint: / typecheck: / test:   the commands found
    note: <why a runner was skipped>
    candidate: <evidence of a custom setup that was reported, not run>
    ask: <present when candidates exist but none could be chosen>
Exit 0 when it ran, whether or not it found a gate. Exit 2 with a reason on stderr for a
broken explicit declaration. Exit 4 when this interpreter cannot read TOML (needs 3.11+).
"""

from __future__ import annotations

import argparse
import ast
import configparser
import itertools
import json
import os
import re
import shlex
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

try:
    import tomllib
except ImportError:
    print("gate_discovery: needs python 3.11+ for tomllib", file=sys.stderr)
    sys.exit(4)

sys.path.insert(0, str(Path(__file__).resolve().parent))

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


def pick(runner: Runner, lang: str) -> dict[str, str] | None:
    """Commands from a runner that defines the full set for this language."""
    if runner.prebuilt is not None:
        return dict(runner.prebuilt)
    if lang in {"bash", "posix"}:
        commands = {}
        for role in PROFILES[lang].required_roles:
            name = find(runner, role, lang)
            if name is None:
                return None
            commands[role] = runner.command(name)
        fmt = find(runner, "format", lang)
        if fmt is not None:
            commands["format"] = runner.command(fmt)
        return commands
    lint, test = find(runner, "lint", lang), find(runner, "test", lang)
    fmt = find(runner, "format", lang)
    commands: dict[str, str] = {}
    if fmt is not None:
        commands["format"] = runner.command(fmt)
    if lint is None or test is None:
        return None
    if not PROFILES[lang].needs_typecheck:
        return {**commands, "lint": runner.command(lint), "test": runner.command(test)}
    typecheck = find(runner, "typecheck", lang)
    if typecheck is None:
        return None
    return {
        **commands,
        "lint": runner.command(lint),
        "typecheck": runner.command(typecheck),
        "test": runner.command(test),
    }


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


# --- reading each runner's own files --------------------------------------------------------


def make_runner(root: Path, name: str = "Makefile") -> Runner | None:
    path = root / name
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    names = frozenset(
        re.findall(r"^([A-Za-z0-9][A-Za-z0-9_./-]*)\s*::?(?!=)", text, re.M)
    )
    return Runner("makefile", name, None, names, lambda task: f"make {task}")


def _shown_recipes(lang: str) -> tuple[str, ...]:
    profile = PROFILES[lang]
    if profile.needs_typecheck:
        return (*profile.required_roles, "gate", "check")
    if profile.format_names is None:
        return (profile.format_label, *profile.required_roles)
    return (*ALIASES["format"], *profile.format_names, *profile.required_roles)


def just_runner(
    root: Path, notes: list[str], name: str | None = None, lang: str = "python"
) -> Runner | None:
    justfile = name or next((c for c in JUSTFILES if (root / c).is_file()), None)
    if justfile is None or not (root / justfile).is_file():
        return None
    import justfile_recipes as jr

    path = root / justfile
    try:
        source = path.read_text(encoding="utf-8")
        engine, usable = jr.usable_recipes(
            path, source, allow_execution=lang not in {"bash", "posix"}
        )
    except jr.JustRejected as error:
        notes.append(f"{justfile} found but unusable: {error}; using the next rung")
        return None
    except (OSError, UnicodeDecodeError) as error:
        notes.append(f"{justfile} found but unreadable: {error}; using the next rung")
        return None
    if engine == "parser" and lang not in {"bash", "posix"}:
        shown = [r for r in _shown_recipes(lang) if r in usable]
        if shown:
            notes.append(
                f"{justfile} defines {', '.join(shown)} but `just` is not installed, "
                "so the justfile gate is skipped; install just to use it"
            )
        return None
    prefix = f"just --justfile {justfile}" if name else "just"
    return Runner(
        "justfile", justfile, "just", frozenset(usable), lambda task: f"{prefix} {task}"
    )


def _toml(path: Path) -> dict[str, object]:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def _table(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    items = cast("dict[object, object]", value)
    return {str(key): item for key, item in items.items()}


def _explicit_gate(path: Path) -> dict[str, object]:
    try:
        with path.open("rb") as handle:
            declaration = tomllib.load(handle)
    except (OSError, ValueError) as error:
        raise ExplicitError(f"cannot read {path}: {error}") from error
    return _table(declaration.get("gate"))


def mise_runner(root: Path) -> Runner | None:
    names: set[str] = set()
    where = ""
    for rel in MISE_CONFIGS:
        path = root / rel
        if path.is_file():
            where = where or rel
            names.update(_table(_toml(path).get("tasks")))
    for rel in MISE_TASK_DIRS:
        directory = root / rel
        if not directory.is_dir():
            continue
        for item in sorted(directory.rglob("*")):
            if item.is_file() and os.access(item, os.X_OK):
                parts = item.relative_to(directory).with_suffix("").parts
                names.add(":".join(parts))
                where = where or rel
    if not where:
        return None
    return Runner(
        "mise", where, "mise", frozenset(names), lambda task: f"mise run {task}"
    )


def taskfile_runner(root: Path) -> Runner | None:
    name = next((c for c in TASKFILES if (root / c).is_file()), None)
    if name is None:
        return None
    lines = (root / name).read_text(encoding="utf-8", errors="replace").splitlines()
    names: set[str] = set()
    in_tasks = False
    indent = -1
    current = ""
    skipped: set[str] = set()
    for raw in lines:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        depth = len(raw) - len(raw.lstrip())
        if depth == 0:
            in_tasks = raw.split("#")[0].strip() == "tasks:"
            indent = -1
            continue
        if not in_tasks:
            continue
        if indent < 0:
            indent = depth
        key = re.match(r"""\s*["']?([A-Za-z0-9_:.-]+)["']?\s*:""", raw)
        if depth == indent and key:
            current = key.group(1)
            names.add(current)
        elif depth > indent and current:
            body = raw.strip()
            if body.startswith("requires:") or re.match(r"internal:\s*true", body):
                skipped.add(current)
    return Runner(
        "task", name, "task", frozenset(names - skipped), lambda task: f"task {task}"
    )


def nox_runner(root: Path) -> Runner | None:
    path = root / "noxfile.py"
    if not path.is_file():
        return None
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return None
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for decorator in node.decorator_list:
            call = decorator.func if isinstance(decorator, ast.Call) else decorator
            label = (
                call.attr
                if isinstance(call, ast.Attribute)
                else getattr(call, "id", "")
            )
            if label != "session":
                continue
            session = node.name
            if isinstance(decorator, ast.Call):
                for keyword in decorator.keywords:
                    if keyword.arg == "name" and isinstance(
                        keyword.value, ast.Constant
                    ):
                        session = str(keyword.value.value)
            names.add(session)
    return Runner(
        "nox", "noxfile.py", "nox", frozenset(names), lambda task: f"nox -s {task}"
    )


def tox_runner(root: Path) -> Runner | None:
    names: set[str] = set()
    where = ""
    ini_text = ""
    if (root / "tox.ini").is_file():
        where = "tox.ini"
        ini_text = (root / "tox.ini").read_text(encoding="utf-8", errors="replace")
    pyproject = _table(_toml(root / "pyproject.toml").get("tool"))
    tox_table = _table(pyproject.get("tox"))
    legacy = tox_table.get("legacy_tox_ini")
    if isinstance(legacy, str):
        where = where or "pyproject.toml"
        ini_text += "\n" + legacy
    if ini_text:
        parser = configparser.RawConfigParser(strict=False)
        try:
            parser.read_string(ini_text)
        except configparser.Error:
            return None
        for section in parser.sections():
            if section.startswith("testenv:"):
                names.update(
                    part.strip() for part in section[8:].split(",") if part.strip()
                )
        for key in ("envlist", "env_list"):
            if parser.has_option("tox", key):
                names.update(re.split(r"[,\s]+", parser.get("tox", key).strip()))
    for rel, table in (
        ("tox.toml", _toml(root / "tox.toml")),
        ("pyproject.toml", tox_table),
    ):
        envs = _table(table.get("env"))
        listed = table.get("env_list")
        if envs or isinstance(listed, list):
            where = where or rel
            names.update(envs)
            if isinstance(listed, list):
                names.update(str(item) for item in cast("list[object]", listed))
    names.discard("")
    if not where:
        return None
    return Runner("tox", where, "tox", frozenset(names), lambda task: f"tox -e {task}")


def poe_runner(root: Path) -> Runner | None:
    tool = _table(_toml(root / "pyproject.toml").get("tool"))
    tasks = _table(_table(tool.get("poe")).get("tasks"))
    if not tasks:
        return None
    return Runner(
        "poe", "pyproject.toml", "poe", frozenset(tasks), lambda task: f"poe {task}"
    )


def hatch_runner(root: Path) -> Runner | None:
    tool = _table(_toml(root / "pyproject.toml").get("tool"))
    envs = _table(_table(_table(tool.get("hatch")).get("envs")))
    where = "pyproject.toml"
    if not envs and (root / "hatch.toml").is_file():
        envs, where = _table(_toml(root / "hatch.toml").get("envs")), "hatch.toml"
    commands: dict[str, str] = {}
    for env_name, env in envs.items():
        for script in _table(_table(env).get("scripts")):
            prefix = "" if env_name == "default" else f"{env_name}:"
            commands.setdefault(script, f"hatch run {prefix}{script}")
    if not commands:
        return None
    return Runner(
        "hatch", where, "hatch", frozenset(commands), lambda task: commands[task]
    )


def pdm_runner(root: Path) -> Runner | None:
    tool = _table(_toml(root / "pyproject.toml").get("tool"))
    scripts = {
        k
        for k in _table(_table(tool.get("pdm")).get("scripts"))
        if not k.startswith("_")
    }
    if not scripts:
        return None
    return Runner(
        "pdm",
        "pyproject.toml",
        "pdm",
        frozenset(scripts),
        lambda task: f"pdm run {task}",
    )


def cargo_alias_runner(root: Path) -> Runner | None:
    for rel in (".cargo/config.toml", ".cargo/config"):
        aliases = _table(_toml(root / rel).get("alias"))
        if aliases:
            names = frozenset(aliases)
            # `cargo test` is built in, so a project that only aliases `lint` still has a test step.
            return Runner(
                "cargo-alias",
                rel,
                "cargo",
                names | {"test"},
                lambda task: f"cargo {task}",
            )
    return None


def xtask_runner(root: Path) -> Runner | None:
    for rel in ("xtask", "crates/xtask"):
        crate = root / rel
        if not (crate / "Cargo.toml").is_file():
            continue
        words: set[str] = set()
        for source in (crate / "src").rglob("*.rs"):
            text = source.read_text(encoding="utf-8", errors="replace")
            words.update(re.findall(r'"([a-z][a-z-]*)"', text))
        aliased = "xtask" in _table(_toml(root / ".cargo/config.toml").get("alias"))
        prefix = "cargo xtask" if aliased else f"cargo run --package {crate.name} --"
        return Runner(
            "xtask",
            f"{rel}/src",
            "cargo",
            frozenset(words),
            lambda task, prefix=prefix: f"{prefix} {task}",
        )
    return None


# --- CMake presets (profiles with cmake_aware set) -------------------------------------------

CMAKE_GENERATED = "# CMAKE generated file"
PRESET_FILES = ("CMakePresets.json", "CMakeUserPresets.json")
PRESET_KINDS = ("configure", "build", "test")
PRESET_KEYS = tuple(f"{kind}_preset" for kind in PRESET_KINDS)
_TRUE_WORDS = frozenset({"ON", "TRUE", "1", "YES", "Y"})

PresetTable = dict[str, dict[str, object]]


def cmake_generated(path: Path) -> bool:
    """True when *path* is a Makefile CMake wrote into the source tree."""
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            return handle.readline().startswith(CMAKE_GENERATED)
    except OSError:
        return False


def _objects(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [table for item in cast("list[object]", value) if (table := _table(item))]


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if not isinstance(value, list):
        return []
    return [item for item in cast("list[object]", value) if isinstance(item, str)]


def read_presets(root: Path) -> dict[str, PresetTable]:
    """Presets by kind and name, from both preset files and every file they include."""
    found: dict[str, PresetTable] = {kind: {} for kind in (*PRESET_KINDS, "workflow")}
    seen: set[Path] = set()
    pending = [root / name for name in PRESET_FILES]
    while pending:
        path = pending.pop(0)
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        try:
            data = _table(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
        for kind, table in found.items():
            for preset in _objects(data.get(f"{kind}Presets")):
                name = preset.get("name")
                if isinstance(name, str):
                    _ = table.setdefault(name, preset)
        pending += [path.parent / item for item in _strings(data.get("include"))]
    return found


def _inherited(
    table: PresetTable, name: str, depth: int = 0
) -> list[dict[str, object]]:
    """The preset and its ancestors, nearest first, as CMake resolves `inherits`."""
    preset = table.get(name)
    if preset is None or depth > 32:
        return []
    chain = [preset]
    for parent in _strings(preset.get("inherits")):
        chain += _inherited(table, parent, depth + 1)
    return chain


def preset_field(table: PresetTable, name: str, key: str) -> object:
    return next((p[key] for p in _inherited(table, name) if key in p), None)


def cache_variables(table: PresetTable, name: str) -> dict[str, str]:
    """A configure preset's cacheVariables as strings, ancestors first, own values last."""
    merged: dict[str, str] = {}
    for preset in reversed(_inherited(table, name)):
        for key, value in _table(preset.get("cacheVariables")).items():
            nested = _table(value)
            raw = nested.get("value") if nested else value
            if isinstance(raw, bool):
                merged[key] = "ON" if raw else "OFF"
            elif isinstance(raw, str):
                merged[key] = raw
    return merged


def _expand_binary_dir(raw: str, preset: str) -> str | None:
    text = raw.replace("${sourceDir}", ".").replace("${presetName}", preset)
    if "$" in text:
        return None
    return os.path.normpath(text)


@dataclass(frozen=True)
class PresetPlan:
    """The configure, build and test presets the gate runs, and where they build."""

    configure: str
    build: str
    test: str
    binary_dir: str
    exports_database: bool

    def configure_command(self) -> str:
        export = "" if self.exports_database else " -DCMAKE_EXPORT_COMPILE_COMMANDS=ON"
        return f"cmake --preset {shlex.quote(self.configure)}{export}"

    def default_tidy(self) -> str:
        return f"run-clang-tidy -p {shlex.quote(self.binary_dir)} -quiet"

    def lint(self, tidy_steps: list[str]) -> str:
        build = f"cmake --build --preset {shlex.quote(self.build)}"
        return " && ".join([self.configure_command(), build, *tidy_steps])

    def test_command(self) -> str:
        return f"ctest --preset {shlex.quote(self.test)} --no-tests=error"


def gate_preset_names(root: Path, lang: str) -> tuple[str, str, str] | None:
    """Preset names from [gate]; an incomplete or non-string set is an explicit error."""
    path = find_conventions(root, lang)
    if path is None:
        return None
    gate = _explicit_gate(path)
    given = {key: gate[key] for key in PRESET_KEYS if key in gate}
    if not given:
        return None
    if not all(isinstance(value, str) and value for value in given.values()):
        raise ExplicitError("[gate] preset names must be non-empty strings")
    missing = [key for key in PRESET_KEYS if key not in given]
    if missing:
        raise ExplicitError(f"[gate] names presets but is missing {', '.join(missing)}")
    configure, build, test = (str(given[key]) for key in PRESET_KEYS)
    return configure, build, test


def preset_plan(root: Path, names: tuple[str, str, str]) -> PresetPlan | str:
    """The plan for *names*, or the reason it cannot be built. Names are read, never guessed."""
    presets = read_presets(root)
    for kind, name in zip(PRESET_KINDS, names, strict=True):
        preset = presets[kind].get(name)
        if preset is None:
            return f"CMakePresets.json has no {kind} preset named {name}"
        if preset.get("hidden") is True:
            return f"the {kind} preset {name} is hidden and cannot be used"
    configure = presets["configure"]
    raw = preset_field(configure, names[0], "binaryDir")
    if not isinstance(raw, str):
        return f"the configure preset {names[0]} sets no binaryDir"
    binary_dir = _expand_binary_dir(raw, names[0])
    if binary_dir is None:
        return f"the binaryDir {raw!r} of preset {names[0]} uses a macro the resolver cannot expand"
    export = cache_variables(configure, names[0]).get(
        "CMAKE_EXPORT_COMPILE_COMMANDS", ""
    )
    return PresetPlan(*names, binary_dir, export.upper() in _TRUE_WORDS)


def _preset_commands(plan: PresetPlan) -> dict[str, str]:
    return {"lint": plan.lint([plan.default_tidy()]), "test": plan.test_command()}


def cmake_preset_runner(root: Path) -> Runner | None:
    """Presets named in [gate], else configure, build and test presets all named gate."""
    try:
        names = gate_preset_names(root, "cpp")
    except ExplicitError:
        return None
    plan = preset_plan(root, names or ("gate", "gate", "gate"))
    if isinstance(plan, str):
        return None
    commands = _preset_commands(plan)
    return Runner(
        "cmake-preset",
        "CMakePresets.json",
        "cmake",
        frozenset(commands),
        lambda task: commands[task],
        commands,
    )


def preset_candidates(root: Path) -> list[str]:
    presets = read_presets(root)
    found = [
        f"preset: {kind} preset {name}"
        for kind in PRESET_KINDS
        for name, preset in presets[kind].items()
        if preset.get("hidden") is not True
    ]
    found += [
        f"preset: workflow preset {name} (not used: a workflow can skip the format and tidy steps)"
        for name in presets["workflow"]
    ]
    return found


def _bare_format_note(
    runner: Runner, lang: str, commands: Mapping[str, str]
) -> str | None:
    """Say why a `format` or `fmt` recipe was not taken as the format check."""
    if PROFILES[lang].format_names is None or "format" in commands:
        return None
    bare = [name for name in ALIASES["format"] if name in runner.names]
    if not bare:
        return None
    shown = ", ".join(f"`{name}`" for name in bare)
    return (
        f"{runner.where} defines a bare {shown} target, which usually rewrites files, so it is "
        "not used as the format check; only check-style names such as format-check count"
    )


NATIVE_RUNNERS: dict[str, Callable[[Path], Runner | None]] = {
    "nox": nox_runner,
    "tox": tox_runner,
    "poe": poe_runner,
    "hatch": hatch_runner,
    "pdm": pdm_runner,
    "cargo-alias": cargo_alias_runner,
    "xtask": xtask_runner,
    "cmake-preset": cmake_preset_runner,
}


def native_runners(root: Path, lang: str) -> list[Runner]:
    found = [NATIVE_RUNNERS[name](root) for name in PROFILES[lang].native_runners]
    return [runner for runner in found if runner is not None]


# --- the ladder -----------------------------------------------------------------------------


def _skip_note(runner: Runner, lang: str) -> str | None:
    """Say why a runner that defines the needed tasks cannot be used."""
    needed = PROFILES[lang].required_roles
    relevant = [role for role in needed if find(runner, role, lang) is not None]
    if not relevant or not exe_missing(runner):
        return None
    return (
        f"{runner.where} defines {', '.join(relevant)} but `{runner.exe}` is not installed, "
        f"so the {runner.label} gate is skipped; install {runner.exe} to use it"
    )


def run_runners(root: Path, lang: str, result: Result) -> bool:
    notes = result.notes if result.notes is not None else []
    result.notes = notes

    def usable(runner: Runner | None) -> Runner | None:
        if runner is None:
            return None
        # A recognized shell gate remains authoritative even without its runner.
        # The explicit full gate must report it incomplete, not pass defaults.
        if lang in {"bash", "posix"}:
            return runner
        note = _skip_note(runner, lang)
        if note is not None:
            notes.append(note)
            return None
        return runner

    def take(runner: Runner | None, commands: dict[str, str] | None) -> bool:
        if runner is None or commands is None:
            return False
        result.source, result.commands = runner.label, commands
        if lang in {"bash", "posix"} and exe_missing(runner):
            notes.append(
                f"{runner.where} gate requires `{runner.exe}`, which is not installed; "
                "the project gate is preserved and --full will be incomplete"
            )
        note = _bare_format_note(runner, lang, commands)
        if note is not None:
            notes.append(note)
        return True

    profile = PROFILES[lang]
    make = make_runner(root)
    if lang in {"bash", "posix"} and make is not None:
        make = usable(Runner(make.label, make.where, "make", make.names, make.command))
    if make and profile.cmake_aware and cmake_generated(root / make.where):
        notes.append(
            f"{make.where} was generated by CMake (it starts with `{CMAKE_GENERATED}`), "
            "so it is skipped"
        )
        make = None
    if make and take(make, pick(make, lang)):
        return True
    just = just_runner(root, notes, lang=lang)
    just = usable(just)
    if just and take(just, pick(just, lang)):
        return True
    if make and take(make, pick_gate(make, lang, ("gate",))):
        return True
    if just and take(just, pick_gate(just, lang, ("gate", "check"))):
        return True
    for runner in (
        mise_runner(root),
        taskfile_runner(root),
        *native_runners(root, lang),
    ):
        runner = usable(runner)
        if runner and (
            take(runner, pick(runner, lang))
            or take(runner, pick_gate(runner, lang, ("gate", "check")))
        ):
            return True
    if profile.cmake_aware:
        presets = preset_candidates(root)
        if presets:
            result.candidates = (
                presets + ci_candidates(root, lang) + doc_candidates(root, lang)
            )
            result.ask = (
                "CMakePresets.json defines presets, but not configure, build and test presets "
                "all named gate, and the resolver never guesses a preset; ask the owner, or name "
                "them with configure_preset, build_preset and test_preset in [gate] of "
                f"{CONVENTIONS[lang]}"
            )
            return True
    return False


def _is_script(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def script_candidates(root: Path, lang: str = "") -> dict[str, list[str]]:
    roles: dict[str, list[str]] = {}
    for directory in SCRIPT_DIRS:
        base = root / directory
        if not base.is_dir():
            continue
        for item in sorted(base.iterdir()):
            pattern = SHELL_SCRIPT_ROLE if lang in {"bash", "posix"} else SCRIPT_ROLE
            match = pattern.match(item.stem.lower()) if _is_script(item) else None
            if match is None:
                continue
            stem = match.group(1).replace("_", "-")
            role = {
                "syntax-check": "syntax",
                "check-syntax": "syntax",
                "format-check": "format",
                "check-format": "format",
                "shfmt-check": "format",
                "fmt-check": "format",
                "types": "typecheck",
                "type-check": "typecheck",
                "tests": "test",
                "fmt": "format",
                "check": "gate",
                "ci": "gate",
            }.get(stem, stem)
            roles.setdefault(role, []).append(f"./{directory}/{item.name}")
    return roles


def ci_candidates(root: Path, lang: str) -> list[str]:
    words = command_words(lang)
    files = (
        sorted((root / ".github/workflows").glob("*.y*ml"))
        if (root / ".github/workflows").is_dir()
        else []
    )
    files += [root / rel for rel in CI_FILES if (root / rel).is_file()]
    found: list[str] = []
    for path in files:
        label = path.relative_to(root).as_posix()
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            text = raw.strip()
            if not text or text.startswith(
                ("#", "uses:", "name:", "- name:", "- uses:")
            ):
                continue
            text = re.sub(
                r"^(?:-\s+)*(?:(?:run|script|command|commands|cmd):\s*)?", "", text
            )
            text = text.strip().strip("|>-").strip().strip("\"'")
            if not text or re.match(r"^[\w.-]+:(\s|$)", text) or not words.search(text):
                continue
            entry = f"ci: {label}: {text}"
            if entry not in found:
                found.append(entry)
            if len(found) >= MAX_CI:
                return found
    return found


def doc_candidates(root: Path, lang: str) -> list[str]:
    words = command_words(lang)
    found: list[str] = []
    for rel in DOC_FILES:
        path = root / rel
        if not path.is_file():
            continue
        heading = ""
        relevant = False
        fence = False
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if raw.startswith("```"):
                fence = not fence
                continue
            if not fence and raw.startswith("#"):
                heading = raw.lstrip("# ").strip()
                relevant = bool(
                    re.search(r"test|lint|check|develop|contribut|build", heading, re.I)
                )
                continue
            if not relevant:
                continue
            for text in (
                [raw.strip()]
                if fence or raw.startswith("    ")
                else re.findall(r"`([^`]+)`", raw)
            ):
                text = text.removeprefix("$ ").strip()
                if text and words.search(text):
                    entry = f"doc: {rel} under '{heading}': {text}"
                    if entry not in found:
                        found.append(entry)
                if len(found) >= MAX_DOC:
                    return found
    return found


def run_custom(root: Path, lang: str, result: Result) -> bool:
    roles = script_candidates(root, lang)
    candidates = [
        f"script: {path}  ({role})"
        for role, paths in sorted(roles.items())
        for path in paths
    ]
    candidates += ci_candidates(root, lang) + doc_candidates(root, lang)
    result.candidates = candidates
    single = {role: paths[0] for role, paths in roles.items() if len(paths) == 1}
    if lang in {"bash", "posix"}:
        single = {role: shlex.quote(path) for role, path in single.items()}
    clean = all(len(paths) == 1 for paths in roles.values())
    profile = PROFILES[lang]
    kept = ("format", *profile.required_roles)
    if clean and set(profile.required_roles) <= single.keys():
        result.commands = {
            role: single[role]
            for role in PROFILES[lang].print_order
            if role in kept and role in single
        }
    elif clean and lang in {"bash", "posix"} and set(roles) == {"gate"}:
        result.commands = {"test": single["gate"]}
    elif clean and profile.needs_typecheck and set(roles) == {"gate"}:
        result.commands = {"typecheck": single["gate"]}
    if result.commands is not None:
        result.source = "script"
        return True
    if roles or (lang in {"bash", "posix"} and candidates):
        listing = ", ".join(
            sorted(
                single.values()
                if clean
                else itertools.chain.from_iterable(roles.values())
            )
        )
        result.ask = (
            f"found scripts ({listing}) but cannot tell which command is the project gate; "
            "ask the owner, or add [gate] to "
            f"{CONVENTIONS[lang]} so the choice is explicit"
        )
    return result.commands is not None


def find_conventions(root: Path, lang: str) -> Path | None:
    cursor = root.resolve()
    while True:
        candidate = cursor / CONVENTIONS[lang]
        if candidate.is_file():
            return candidate
        if (cursor / ".git").exists() or cursor.parent == cursor:
            return None
        cursor = cursor.parent


def run_explicit(root: Path, lang: str, legacy_present: bool, result: Result) -> bool:
    if lang in {"bash", "posix"}:
        from shell_support import load_config

        try:
            config = load_config(root)
            configured = config.bash_gate if lang == "bash" else config.posix_gate
        except ValueError as error:
            raise ExplicitError(str(error)) from error
        commands = {
            role: value
            for role in PROFILES[lang].print_order
            if (value := getattr(configured, role)) is not None
        }
        if commands:
            result.source, result.commands = "explicit", commands
            return True
        return False
    path = find_conventions(root, lang)
    if path is None:
        return False
    gate = _explicit_gate(path)
    if PROFILES[lang].cmake_aware and _run_explicit_presets(root, lang, gate, result):
        return True
    generic = {key: gate.get(key, "") for key in GENERIC_KEYS}
    for key, value in generic.items():
        if not isinstance(value, str):
            raise ExplicitError(f"[gate] {key} must be a string")
    given = {key: str(value) for key, value in generic.items() if value}
    if legacy_present:
        if given:
            raise ExplicitError(
                "[gate] cannot mix makefile, justfile or script keys with command keys"
            )
        return False
    names = {k: gate.get(k, "") for k in ("makefile", "justfile")}
    for key, value in names.items():
        if not isinstance(value, str):
            raise ExplicitError(f"[gate] {key} must be a string")
    named = {
        key: value for key, value in names.items() if isinstance(value, str) and value
    }
    if lang != "typescript" and any(k in gate for k in LEGACY_KEYS):
        raise ExplicitError(
            "[gate] *_script keys name package.json scripts; they apply to the typescript plugin only"
        )
    if not named and not given:
        return False
    if named and given:
        raise ExplicitError("[gate] cannot mix makefile or justfile with command keys")
    if len(named) > 1:
        raise ExplicitError("[gate] names both a makefile and a justfile")
    notes: list[str] = result.notes if result.notes is not None else []
    result.notes = notes
    if named:
        key, value = next(iter(named.items()))
        if key == "makefile":
            if value != "Makefile":
                raise ExplicitError(
                    "[gate] makefile must name the Makefile at the project root"
                )
            if PROFILES[lang].cmake_aware and cmake_generated(root / value):
                raise ExplicitError(
                    "[gate] makefile names a Makefile generated by CMake"
                )
            runner = make_runner(root, value)
        else:
            if value not in JUSTFILES:
                raise ExplicitError(
                    "[gate] justfile must be justfile, Justfile or .justfile"
                )
            if shutil.which("just") is None:
                raise ExplicitError(
                    "[gate] justfile needs `just`, which is not on PATH"
                )
            runner = just_runner(root, notes, value, lang)
            if runner is None:
                raise ExplicitError(
                    f"[gate] justfile {value} is missing or unusable: {'; '.join(notes)}"
                )
        if runner is None:
            raise ExplicitError(f"[gate] {key} {value} is missing")
        commands = pick(runner, lang)
        if commands is None:
            raise ExplicitError(
                f"[gate] {value} is missing required recipes that run without arguments"
            )
        result.source, result.commands = "explicit", commands
        note = _bare_format_note(runner, lang, commands)
        if note is not None:
            notes.append(note)
        return True
    needed = PROFILES[lang].required_roles
    missing = [key for key in needed if key not in given]
    if missing:
        raise ExplicitError(f"[gate] is incomplete: missing {', '.join(missing)}")
    result.source, result.commands = "explicit", given
    return True


def _run_explicit_presets(
    root: Path, lang: str, gate: Mapping[str, object], result: Result
) -> bool:
    """[gate] names the configure, build and test presets: they win over every runner."""
    names = gate_preset_names(root, lang)
    if names is None:
        return False
    if any(gate.get(key) for key in (*GENERIC_KEYS, "makefile", "justfile")):
        raise ExplicitError(
            "[gate] cannot mix preset names with commands or a named runner"
        )
    plan = preset_plan(root, names)
    if isinstance(plan, str):
        raise ExplicitError(f"[gate] {plan}")
    result.source, result.commands = "explicit", _preset_commands(plan)
    return True


def render(result: Result, lang: str, style: str) -> str:
    out = [f"source: {result.source}"]
    profile = PROFILES[lang]
    for role in profile.print_order:
        command = (result.commands or {}).get(role)
        if command is None:
            continue
        label = profile.format_label if role == "format" else role
        out.append(
            f"{label + ':':<11}{command}"
            if style == "padded"
            else f"{label}: {command}"
        )
    out += [f"note: {note}" for note in result.notes or []]
    out += [f"candidate: {entry}" for entry in result.candidates or []]
    if result.ask:
        out.append(f"ask: {result.ask}")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lang", required=True, choices=sorted(PROFILES))
    parser.add_argument("--root", required=True)
    parser.add_argument(
        "--stage", default="all", choices=["explicit", "runners", "custom", "all"]
    )
    parser.add_argument("--style", default="padded", choices=["padded", "plain"])
    parser.add_argument("--legacy-present", action="store_true")
    args = parser.parse_args(argv[1:])
    root = Path(args.root)
    result = Result(notes=[])
    stages = ["explicit", "runners", "custom"] if args.stage == "all" else [args.stage]
    try:
        for stage in stages:
            if stage == "explicit" and run_explicit(
                root, args.lang, args.legacy_present, result
            ):
                break
            if stage == "runners" and run_runners(root, args.lang, result):
                break
            if stage == "custom" and run_custom(root, args.lang, result):
                break
    except ExplicitError as error:
        print(str(error), file=sys.stderr)
        return 2
    print(render(result, args.lang, args.style))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
