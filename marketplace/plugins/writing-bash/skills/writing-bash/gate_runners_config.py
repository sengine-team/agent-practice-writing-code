# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/gate_runners_config.py.tmpl
# Regenerate with: just hooks
"""Readers for runners whose task names sit in a config file: mise, Task, poe, hatch and pdm.

Every reader returns a Runner or None and never runs a project command.
"""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING

from gate_profiles import (
    MISE_CONFIGS,
    MISE_TASK_DIRS,
    TASKFILES,
    Runner,
    as_table,
    read_toml,
)

if TYPE_CHECKING:
    from pathlib import Path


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
