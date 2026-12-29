"""Read the markup profile a project names in html-conventions.toml."""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING, Final

from json_objects import object_dict

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

PROFILES: Final = frozenset({"web-html5", "epub-xhtml5-se", "static-docs"})
PROFILE_ALIASES: Final = {
    "web-html5": "web-html5",
    "web": "web-html5",
    "html5": "web-html5",
    "epub-xhtml5-se": "epub-xhtml5-se",
    "epub": "epub-xhtml5-se",
    "se": "epub-xhtml5-se",
    "xhtml": "epub-xhtml5-se",
    "xhtml5": "epub-xhtml5-se",
    "static-docs": "static-docs",
    "static": "static-docs",
    "docs": "static-docs",
}
CONFIG_NAME: Final = "html-conventions.toml"
MAX_CONFIG_WALK: Final = 32


class ProfileError(Exception):
    """Raised when a profile name or html-conventions.toml cannot be used."""


def normalize_profile(name: str) -> str:
    profile = PROFILE_ALIASES.get(name.strip().lower())
    if profile is None:
        known = ", ".join(sorted(PROFILES))
        raise ProfileError(f"unknown profile {name!r}; use {known}")
    return profile


def _config_folders(path: Path) -> Iterator[Path]:
    """Yield the folders that may hold the settings, up to the Git root."""
    start = path if path.is_dir() else path.parent
    git_root = _git_root(start)
    for folder in [start, *start.parents][:MAX_CONFIG_WALK]:
        yield folder
        if folder == git_root:
            return


def configured_profile(path: Path) -> str | None:
    for folder in _config_folders(path):
        candidate = folder / CONFIG_NAME
        if candidate.is_file():
            return _read_configured_profile(candidate)
    return None


def _git_root(start: Path) -> Path | None:
    for folder in [start, *start.parents]:
        if (folder / ".git").exists():
            return folder
    return None


def _read_configured_profile(path: Path) -> str:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ProfileError(f"{path}: {exc}") from exc
    html = object_dict(data.get("html"))
    if html is None:
        raise ProfileError(f"{path}: missing [html] table")
    raw = html.get("profile")
    if not isinstance(raw, str) or not raw.strip():
        raise ProfileError(f"{path}: [html] profile must be a non-empty string")
    return normalize_profile(raw)
