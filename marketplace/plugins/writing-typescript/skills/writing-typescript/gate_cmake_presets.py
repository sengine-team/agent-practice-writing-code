# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/gate_cmake_presets.py.tmpl
# Regenerate with: just hooks
"""CMake preset files read into tables, with `inherits` and cacheVariables resolved.

Presets are read, never guessed or run. gate_cmake.py builds the gate commands from them.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

from gate_profiles import as_table

if TYPE_CHECKING:
    from pathlib import Path

PRESET_FILES = ("CMakePresets.json", "CMakeUserPresets.json")
PRESET_KINDS = ("configure", "build", "test")

PresetTable = dict[str, dict[str, object]]


def _objects(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [table for item in cast("list[object]", value) if (table := as_table(item))]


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
            data = as_table(json.loads(path.read_text(encoding="utf-8")))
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
        for key, value in as_table(preset.get("cacheVariables")).items():
            nested = as_table(value)
            raw = nested.get("value") if nested else value
            if isinstance(raw, bool):
                merged[key] = "ON" if raw else "OFF"
            elif isinstance(raw, str):
                merged[key] = raw
    return merged
