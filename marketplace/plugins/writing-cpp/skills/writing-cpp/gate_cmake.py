# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/gate_cmake.py.tmpl
# Regenerate with: just hooks
"""CMake preset reading for the C++ gate: profiles with cmake_aware set.

Presets are read and named, never guessed or run.
"""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gate_cmake_presets import (
    PRESET_KINDS,
    cache_variables,
    preset_field,
    read_presets,
)
from gate_profiles import (
    ExplicitError,
    Runner,
    explicit_gate,
    find_conventions,
)

if TYPE_CHECKING:
    from pathlib import Path

CMAKE_GENERATED = "# CMAKE generated file"
PRESET_KEYS = tuple(f"{kind}_preset" for kind in PRESET_KINDS)
_TRUE_WORDS = frozenset({"ON", "TRUE", "1", "YES", "Y"})


def cmake_generated(path: Path) -> bool:
    """True when *path* is a Makefile CMake wrote into the source tree."""
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            return handle.readline().startswith(CMAKE_GENERATED)
    except OSError:
        return False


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
    gate = explicit_gate(path)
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


def preset_commands(plan: PresetPlan) -> dict[str, str]:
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
    commands = preset_commands(plan)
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
