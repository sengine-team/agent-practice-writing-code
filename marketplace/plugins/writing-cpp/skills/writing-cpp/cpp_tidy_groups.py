"""Grouping translation units by the .clang-tidy rules that govern them, for cpp_report.py."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cpp_model import TidyGroup
from cpp_project import SHIPPED_TIDY

if TYPE_CHECKING:
    from collections.abc import Sequence

    from cpp_project import Override


def nearest_tidy(root: Path, rel: str) -> str | None:
    """The .clang-tidy clang-tidy would read for *rel*, looking no higher than the root."""
    directory = (root / rel).parent
    while True:
        candidate = directory / ".clang-tidy"
        if candidate.is_file():
            return candidate.relative_to(root).as_posix()
        if directory == root or root not in directory.parents:
            return None
        directory = directory.parent


def tidy_groups(
    root: Path, units: Sequence[str], overrides: Sequence[Override]
) -> list[TidyGroup]:
    """Group translation units by the rules that govern them: override, nearest config, shipped."""
    project: dict[str, list[str]] = {}
    overridden: dict[str, list[str]] = {}
    shipped: list[str] = []
    tidy_overrides = [entry for entry in overrides if entry.key == "tidy_config"]
    for rel in sorted(units):
        override = next((entry for entry in tidy_overrides if entry.matches(rel)), None)
        if override is not None:
            overridden.setdefault(override.value, []).append(rel)
            continue
        config = nearest_tidy(root, rel)
        if config is None:
            shipped.append(rel)
        else:
            project.setdefault(config, []).append(rel)
    groups = [
        TidyGroup("project", config, tuple(files), forced=False)
        for config, files in sorted(project.items())
    ]
    groups += [
        TidyGroup("override", config, tuple(files), forced=False)
        for config, files in overridden.items()
    ]
    if shipped:
        groups.append(TidyGroup("shipped", SHIPPED_TIDY, tuple(shipped), forced=True))
    return groups
