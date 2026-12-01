# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/gate_runners.py.tmpl
# Regenerate with: just hooks
"""Readers for each task runner's own files: Make, just, mise, Task, nox, tox and the rest.

Every reader returns a Runner or None and never runs a project command.
"""

from __future__ import annotations

import ast
import configparser
import os
import re
from typing import TYPE_CHECKING, cast

from gate_cmake import cmake_preset_runner
from gate_profiles import (
    ALIASES,
    JUSTFILES,
    MISE_CONFIGS,
    MISE_TASK_DIRS,
    PROFILES,
    TASKFILES,
    Runner,
    as_table,
    read_toml,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

# --- reading each runner's own files --------------------------------------------------------


def make_runner(root: Path, name: str = "Makefile") -> Runner | None:
    path = root / name
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    names = frozenset(
        re.findall(r"^([A-Za-z0-9][A-Za-z0-9_./-]*)\s*::?(?!=)", text, re.MULTILINE)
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



def mise_runner(root: Path) -> Runner | None:
    names: set[str] = set()
    where = ""
    for rel in MISE_CONFIGS:
        path = root / rel
        if path.is_file():
            where = where or rel
            names.update(as_table(read_toml(path).get("tasks")))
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


def _marks_task_skipped(body: str) -> bool:
    return body.startswith("requires:") or bool(re.match(r"internal:\s*true", body))


def _taskfile_names(lines: list[str]) -> frozenset[str]:
    names: set[str] = set()
    skipped: set[str] = set()
    in_tasks = False
    indent = -1
    current = ""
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
        elif depth > indent and current and _marks_task_skipped(raw.strip()):
            skipped.add(current)
    return frozenset(names - skipped)


def taskfile_runner(root: Path) -> Runner | None:
    name = next((c for c in TASKFILES if (root / c).is_file()), None)
    if name is None:
        return None
    lines = (root / name).read_text(encoding="utf-8", errors="replace").splitlines()
    return Runner(
        "task", name, "task", _taskfile_names(lines), lambda task: f"task {task}"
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


def _tox_ini_names(ini_text: str) -> set[str] | None:
    """Names from tox INI text, or None when the text does not parse."""
    parser = configparser.RawConfigParser(strict=False)
    try:
        parser.read_string(ini_text)
    except configparser.Error:
        return None
    names: set[str] = set()
    for section in parser.sections():
        if section.startswith("testenv:"):
            names.update(
                part.strip() for part in section[8:].split(",") if part.strip()
            )
    for key in ("envlist", "env_list"):
        if parser.has_option("tox", key):
            names.update(re.split(r"[,\s]+", parser.get("tox", key).strip()))
    return names


def _tox_ini_source(root: Path, tox_table: dict[str, object]) -> tuple[str, str]:
    """Return where tox INI text was found and the combined text."""
    where = ""
    ini_text = ""
    if (root / "tox.ini").is_file():
        where = "tox.ini"
        ini_text = (root / "tox.ini").read_text(encoding="utf-8", errors="replace")
    legacy = tox_table.get("legacy_tox_ini")
    if isinstance(legacy, str):
        where = where or "pyproject.toml"
        ini_text += "\n" + legacy
    return where, ini_text


def _tox_toml_names(
    root: Path, tox_table: dict[str, object], where: str
) -> tuple[str, set[str]]:
    """Add names from tox.toml and [tool.tox]; return the updated location too."""
    names: set[str] = set()
    for rel, table in (
        ("tox.toml", read_toml(root / "tox.toml")),
        ("pyproject.toml", tox_table),
    ):
        envs = as_table(table.get("env"))
        listed = table.get("env_list")
        if envs or isinstance(listed, list):
            where = where or rel
            names.update(envs)
            if isinstance(listed, list):
                names.update(str(item) for item in cast("list[object]", listed))
    return where, names


def tox_runner(root: Path) -> Runner | None:
    pyproject = as_table(read_toml(root / "pyproject.toml").get("tool"))
    tox_table = as_table(pyproject.get("tox"))
    where, ini_text = _tox_ini_source(root, tox_table)
    names: set[str] = set()
    if ini_text:
        ini_names = _tox_ini_names(ini_text)
        if ini_names is None:
            return None
        names.update(ini_names)
    where, toml_names = _tox_toml_names(root, tox_table, where)
    names.update(toml_names)
    names.discard("")
    if not where:
        return None
    return Runner("tox", where, "tox", frozenset(names), lambda task: f"tox -e {task}")


def poe_runner(root: Path) -> Runner | None:
    tool = as_table(read_toml(root / "pyproject.toml").get("tool"))
    tasks = as_table(as_table(tool.get("poe")).get("tasks"))
    if not tasks:
        return None
    return Runner(
        "poe", "pyproject.toml", "poe", frozenset(tasks), lambda task: f"poe {task}"
    )


def hatch_runner(root: Path) -> Runner | None:
    tool = as_table(read_toml(root / "pyproject.toml").get("tool"))
    envs = as_table(as_table(as_table(tool.get("hatch")).get("envs")))
    where = "pyproject.toml"
    if not envs and (root / "hatch.toml").is_file():
        envs, where = as_table(read_toml(root / "hatch.toml").get("envs")), "hatch.toml"
    commands: dict[str, str] = {}
    for env_name, env in envs.items():
        for script in as_table(as_table(env).get("scripts")):
            prefix = "" if env_name == "default" else f"{env_name}:"
            commands.setdefault(script, f"hatch run {prefix}{script}")
    if not commands:
        return None
    return Runner(
        "hatch", where, "hatch", frozenset(commands), lambda task: commands[task]
    )


def pdm_runner(root: Path) -> Runner | None:
    tool = as_table(read_toml(root / "pyproject.toml").get("tool"))
    scripts = {
        k
        for k in as_table(as_table(tool.get("pdm")).get("scripts"))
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
        aliases = as_table(read_toml(root / rel).get("alias"))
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
        aliased = "xtask" in as_table(read_toml(root / ".cargo/config.toml").get("alias"))
        prefix = "cargo xtask" if aliased else f"cargo run --package {crate.name} --"
        return Runner(
            "xtask",
            f"{rel}/src",
            "cargo",
            frozenset(words),
            lambda task, prefix=prefix: f"{prefix} {task}",
        )
    return None


def bare_format_note(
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

