# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/gate_runners_python.py.tmpl
# Regenerate with: just hooks
"""Readers for the nox and tox runners, which list sessions and environments in Python or INI files.

Every reader returns a Runner or None and never runs a project command.
"""

from __future__ import annotations

import ast
import configparser
import re
from typing import TYPE_CHECKING, cast

from gate_profiles import Runner, as_table, read_toml

if TYPE_CHECKING:
    from pathlib import Path


def _decorator_name(decorator: ast.expr) -> str:
    call = decorator.func if isinstance(decorator, ast.Call) else decorator
    if isinstance(call, ast.Attribute):
        return call.attr
    return getattr(call, "id", "")


def _session_name(
    function: ast.FunctionDef | ast.AsyncFunctionDef, decorator: ast.expr
) -> str:
    """The `name=` given to @nox.session, else the decorated function's own name."""
    if isinstance(decorator, ast.Call):
        for keyword in decorator.keywords:
            if keyword.arg == "name" and isinstance(keyword.value, ast.Constant):
                return str(keyword.value.value)
    return function.name


def nox_runner(root: Path) -> Runner | None:
    path = root / "noxfile.py"
    if not path.is_file():
        return None
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return None
    names = {
        _session_name(node, decorator)
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        for decorator in node.decorator_list
        if _decorator_name(decorator) == "session"
    }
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
