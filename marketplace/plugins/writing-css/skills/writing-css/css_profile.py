"""Find a project's CSS files and the profile that applies to them."""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

_SKIP_DIRS = frozenset({"node_modules", ".git", "dist", "vendor", "coverage"})
_PROFILE_ALIASES = {
    "web": "web-app",
    "web-app": "web-app",
    "epub": "epub-standard-ebooks",
    "epub-standard-ebooks": "epub-standard-ebooks",
    "print": "print-static",
    "print-static": "print-static",
    "print/static": "print-static",
}
_EPUB_MARKERS = ("epub|type", "@namespace epub")


def css_files(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    found: list[Path] = []
    for path in root.rglob("*.css"):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if _SKIP_DIRS.isdisjoint(relative.parts):
            found.append(path)
    return sorted(found)


def project_profile(root: Path) -> str:
    """Return the profile set in css-conventions.toml, else the one the files suggest."""
    start = root if root.is_dir() else root.parent
    for folder in (start, *start.parents):
        configured = _configured_profile(folder / "css-conventions.toml")
        if configured is not None:
            return configured
        if (folder / ".git").exists():
            return _detect_profile(root, folder) or "web-app"
    return _detect_profile(root, start) or "web-app"


def _configured_profile(conventions: Path) -> str | None:
    if not conventions.is_file():
        return None
    value = tomllib.loads(conventions.read_text(encoding="utf-8")).get("profile")
    if not isinstance(value, str):
        return None
    return _PROFILE_ALIASES.get(value.strip().lower())


def _detect_profile(root: Path, folder: Path) -> str | None:
    resolved = root.resolve()
    parts = {part.lower() for part in resolved.parts}
    try:
        relative = resolved.relative_to(folder.resolve())
    except ValueError:
        relative = resolved
    parts.update(part.lower() for part in relative.parts)
    if parts & {"epub", "standard-ebooks", "standardebooks"}:
        return "epub-standard-ebooks"
    if parts & {"print", "print-static"}:
        return "print-static"
    for path in css_files(root):
        text = path.read_text(encoding="utf-8")
        if any(marker in text for marker in _EPUB_MARKERS):
            return "epub-standard-ebooks"
    return None
