"""Finding the compile database and reading the CMake presets' flags for cpp_gate.py."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_discovery as gd
from cpp_database import Database, read_database
from cpp_project import GENERIC_BUILD


def _preset_dirs(root: Path) -> list[Path]:
    """The binaryDir of each visible configure preset that has no unexpanded macro."""
    configure = gd.read_presets(root)["configure"]
    found: list[Path] = []
    for name, preset in configure.items():
        if preset.get("hidden") is True:
            continue
        raw = gd.preset_field(configure, name, "binaryDir")
        if isinstance(raw, str):
            expanded = raw.replace("${sourceDir}", str(root)).replace(
                "${presetName}", name
            )
            if "$" not in expanded:
                found.append(Path(expanded))
    return found


def database_dirs(root: Path) -> list[Path]:
    """Where a compile database may live, in the order the gate looks."""
    found = [root, root / GENERIC_BUILD, root / "build", root / "out"]
    found += sorted(root.glob("cmake-build-*"))
    found += _preset_dirs(root)
    found += sorted(root.glob("build/*")) + sorted(root.glob("out/*"))
    unique: list[Path] = []
    for path in found:
        if path not in unique:
            unique.append(path)
    return unique


def find_database(root: Path) -> Database | None:
    for directory in database_dirs(root):
        path = directory / "compile_commands.json"
        if path.is_file():
            database = read_database(path)
            if database is not None:
                return database
    return None


def preset_flags(root: Path) -> dict[str, list[str]]:
    """Every flag token each visible configure preset passes through its cache variables."""
    configure = gd.read_presets(root)["configure"]
    found: dict[str, list[str]] = {}
    for name, preset in configure.items():
        if preset.get("hidden") is True:
            continue
        tokens: list[str] = []
        for key, value in gd.cache_variables(configure, name).items():
            if key.endswith("FLAGS") or "FLAGS_" in key:
                tokens += value.split()
        found[name] = tokens
    return found
