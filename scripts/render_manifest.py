"""Manifest loading and validation for the hook renderer.

Holds the manifest readers, the output-path and mode checks, the error types,
the generated-file header and the `Rendered` record that `render_hooks.py` and
`render_check.py` share.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import cast

# Hook scripts are invoked directly, so executable is the default.
DEFAULT_MODE = 0o755
# Nothing rendered here may carry setuid, setgid or sticky bits.
_MAX_MODE = 0o777
# Owner write, group read, other read. Owner write because `render` writes the
# file before it chmods it, so a mode without it renders once and then fails
# with PermissionError on every later `just hooks`. Group and other read
# because another uid shares this tree; see CLAUDE.md, "Writing files other
# uids must read".
_REQUIRED_BITS = 0o244

HEADER = (
    "# GENERATED FILE. Do not edit.\n"
    "# Rendered from marketplace/shared/hooks/{template}\n"
    "# Regenerate with: just hooks\n"
)


class UnknownToken(ValueError):
    """A template referenced a token, or an entry named a plugin, the manifest lacks."""


class MissingTemplate(FileNotFoundError):
    """A manifest entry names a template with no file under marketplace/shared/hooks/."""


def as_str(value: object) -> str:
    assert isinstance(value, str)
    return value


def as_dict(value: object) -> dict[str, object]:
    # isinstance can only confirm `dict`, never its erased type parameters;
    # the cast is the boundary that recovers them for the one call site that
    # already verified the runtime shape.
    assert isinstance(value, dict)
    return cast("dict[str, object]", value)


def as_mode(value: object, template: str) -> int:
    """Validate a manifest `mode` as permission bits the generator can re-render.

    Rejects a bool (an int subclass TOML never intends here), a non-integer,
    anything negative or above 0o777, and any mode missing owner write, group
    read or other read. Dropping owner write is the subtle one: the file would
    render once and then break `just hooks` for good.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{template}: mode must be an integer, got {value!r}")
    if not 0 <= value <= _MAX_MODE:
        raise ValueError(
            f"{template}: mode must be permission bits within "
            f"0o0-{_MAX_MODE:#o}, got {value:#o}"
        )
    missing = _REQUIRED_BITS & ~value
    if missing:
        raise ValueError(
            f"{template}: mode must keep owner write and group and other read "
            f"({_REQUIRED_BITS:#o}); {value:#o} is missing {missing:#o}"
        )
    return value


def as_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return cast("list[object]", value)


def load_manifest(root: Path) -> dict[str, object]:
    with (root / "marketplace" / "shared" / "hooks" / "manifest.toml").open("rb") as fh:
        return tomllib.load(fh)


def validate_outputs(
    template: str, plugins: dict[str, object], outputs: dict[str, object]
) -> None:
    """Raise before any file is touched if an entry's outputs are unsafe.

    Covers an unknown plugin, a plugin key containing a path separator, an
    absolute output path, and an output path with a `..` segment. Runs for
    every entry regardless of whether that entry's template file exists.
    """
    for plugin, rel_raw in outputs.items():
        if not isinstance(plugins.get(plugin), dict):
            raise UnknownToken(f"{template} names unknown plugin {plugin}")
        rel = as_str(rel_raw)
        if "/" in plugin or "\\" in plugin:
            raise ValueError(
                f"{template}: plugin key must not contain a path separator: {plugin!r}"
            )
        if PurePosixPath(rel).is_absolute():
            raise ValueError(
                f"{template}: output path for {plugin} must be relative: {rel!r}"
            )
        if ".." in PurePosixPath(rel).parts:
            raise ValueError(
                f"{template}: output path for {plugin} must not contain '..': {rel!r}"
            )


@dataclass(frozen=True, slots=True)
class Rendered:
    """One rendered file: where it goes, what it holds and its permission bits."""

    path: Path
    text: str
    mode: int
