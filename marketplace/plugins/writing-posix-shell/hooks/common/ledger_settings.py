# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/ledger_settings.py.tmpl
# Regenerate with: just hooks
"""Where the touch ledger keeps its records, and for how long."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

_MAX_RECORDS = 256


def state_dirs_for(host: str) -> tuple[Path, ...]:
    override = os.environ.get("WRITING_POSIX_SHELL_TOUCH_STATE_DIR")
    if override:
        return (Path(override).expanduser().resolve(strict=False),)

    plugin_data = os.environ.get("WRITING_POSIX_SHELL_PLUGIN_DATA_DIR")
    candidate_names = {
        "claude": ("CLAUDE_PLUGIN_DATA",),
        "codex": ("PLUGIN_DATA", "CLAUDE_PLUGIN_DATA"),
        "grok": ("GROK_PLUGIN_DATA", "CLAUDE_PLUGIN_DATA"),
    }.get(host, ())
    roots: list[Path] = []
    if plugin_data:
        roots.append(Path(plugin_data))
    for name in candidate_names:
        value = os.environ.get(name)
        if value:
            root = Path(value)
            if root not in roots:
                roots.append(root)
    candidates = [
        *(root / "posix-shell-touches" for root in roots),
        _runtime_state_dir(),
    ]
    state_dirs: list[Path] = []
    for candidate in candidates:
        canonical = candidate.expanduser().resolve(strict=False)
        if canonical not in state_dirs:
            state_dirs.append(canonical)
    return tuple(state_dirs)


def control_dir() -> Path:
    override = os.environ.get("WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR")
    if override:
        return Path(override).resolve(strict=False)
    return _private_temp_root() / "touch-control"


def ttl_seconds() -> int:
    raw = os.environ.get("WRITING_POSIX_SHELL_TOUCH_TTL_SECONDS", "604800")
    ttl = int(raw)
    if ttl <= 0 or ttl > 315_360_000:
        raise ValueError("invalid touch TTL")
    return ttl


def max_records() -> int:
    raw = os.environ.get("WRITING_POSIX_SHELL_TOUCH_MAX_RECORDS", str(_MAX_RECORDS))
    if re.fullmatch(r"[1-9][0-9]*", raw) is None:
        raise ValueError("invalid touch record limit")
    maximum = int(raw)
    if maximum > _MAX_RECORDS:
        raise ValueError("invalid touch record limit")
    return maximum


def _runtime_state_dir() -> Path:
    runtime_root = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_root:
        return Path(runtime_root) / "writing-posix-shell" / "posix-shell-touches"
    return _private_temp_root() / "posix-shell-touches"


def _private_temp_root() -> Path:
    return Path(tempfile.gettempdir()) / f"writing-posix-shell-{os.getuid()}"
