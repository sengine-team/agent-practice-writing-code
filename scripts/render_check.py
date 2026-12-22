"""Drift and orphan checking for the hook renderer.

Compares freshly rendered files with what is on disk and reports generated
files that no manifest output names. Writes nothing.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import TYPE_CHECKING

from render_manifest import HEADER

if TYPE_CHECKING:
    from collections.abc import Sequence

    from render_manifest import Rendered

_SKIP_DIRS = frozenset(
    {"__pycache__", "node_modules", ".venv", "target", ".git", ".pytest_cache"}
)


def is_generated(path: Path) -> bool:
    """True when the first line, or the line after a shebang, is the generated header."""
    marker = HEADER.splitlines()[0]
    try:
        with path.open("r", encoding="utf-8") as fh:
            first = fh.readline().rstrip("\n")
            if first.startswith("#!"):
                first = fh.readline().rstrip("\n")
    except (OSError, UnicodeDecodeError):
        return False
    return first == marker


def orphans(root: Path, expected: set[Path]) -> list[str]:
    """Report generated files under marketplace/plugins/ that no manifest output names."""
    plugins = root / "marketplace" / "plugins"
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(plugins):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        for filename in sorted(filenames):
            path = Path(dirpath) / filename
            if path.resolve() not in expected and is_generated(path):
                found.append(f"{path.relative_to(root)}: orphaned generated file")
    return found


def drift_problems(root: Path, rendered: Sequence[Rendered]) -> list[str]:
    """Return one line per rendered file that is missing or differs from a fresh render.

    Compares content and the full permission bits, and flags generated files no
    manifest output names. Writes nothing.
    """
    problems: list[str] = []
    expected = {item.path.resolve() for item in rendered}
    problems.extend(orphans(root, expected))
    for item in rendered:
        rel = item.path.relative_to(root)
        if not item.path.is_file():
            problems.append(f"{rel}: missing")
            continue
        reasons: list[str] = []
        if item.path.read_text(encoding="utf-8") != item.text:
            reasons.append("content differs")
        actual = stat.S_IMODE(item.path.stat().st_mode)
        if actual != item.mode:
            reasons.append(f"mode is {actual:#o}, expected {item.mode:#o}")
        if reasons:
            problems.append(f"{rel}: {', '.join(reasons)}")
    return problems
