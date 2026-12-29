"""Choose the HTML and XHTML files that the gate checks."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

OWNED = frozenset({".html", ".htm", ".xhtml"})
SKIP_DIRS = frozenset({".git", ".hg", ".svn", "node_modules", ".venv", "dist"})


def collect(root: Path, selected: Sequence[Path]) -> list[Path] | None:
    """Return the selected files, or every one under root; None when one is unusable."""
    return _selected(root, selected) if selected else _found(root)


def _selected(root: Path, selected: Sequence[Path]) -> list[Path] | None:
    paths = [item if item.is_absolute() else root / item for item in selected]
    rejected = [path for path in paths if not _owned(path)]
    for path in rejected:
        sys.stderr.write(f"html_gate.py: not an HTML file: {path}\n")
    return None if rejected else [path.resolve() for path in paths]


def _found(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*")
        if SKIP_DIRS.isdisjoint(path.relative_to(root).parts) and _owned(path)
    )


def _owned(path: Path) -> bool:
    return path.suffix.lower() in OWNED and path.is_file()
