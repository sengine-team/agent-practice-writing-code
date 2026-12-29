# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/ledger_records.py.tmpl
# Regenerate with: just hooks
"""Write, read and remove the paired marker and current files of one touch."""

from __future__ import annotations

import base64
import os
import re
import secrets
from contextlib import suppress
from pathlib import Path

from ledger_files import read_private, replace_private

KEY_PATTERN = re.compile(r"[0-9a-f]{64}")


def record(
    state_dirs: tuple[Path, ...],
    marker_name: str,
    current_path: Path,
    touch_path: Path,
) -> None:
    token = secrets.token_hex(32).encode()
    selected: Path | None = None
    for state_dir in state_dirs:
        marker = state_dir / marker_name
        try:
            state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            state_dir.chmod(0o700)
            replace_private(marker, token)
        except OSError:
            continue
        selected = marker
        break
    if selected is None:
        raise OSError("no usable touch state directory")
    _remove_accessible_markers(state_dirs, marker_name, except_path=selected)
    try:
        replace_private(current_path, _current_content(token, selected, touch_path))
    except OSError:
        with suppress(OSError):
            selected.unlink()
        raise


def consume(state_dirs: tuple[Path, ...], marker_name: str, current_path: Path) -> Path:
    touch_path: Path | None = None
    try:
        current_content, _ = read_private(current_path)
        current_token, _, touch_path = parse_current(current_content)
    except (OSError, ValueError):
        current_token = b""
    found = False
    for state_dir in state_dirs:
        marker = state_dir / marker_name
        try:
            marker_token, _ = read_private(marker)
        except OSError:
            marker_token = b""
        try:
            marker.unlink()
        except OSError:
            continue
        if current_token and secrets.compare_digest(marker_token, current_token):
            found = True
    if not found:
        raise OSError("touch marker not found")
    with suppress(FileNotFoundError):
        current_path.unlink()
    if touch_path is None:
        raise OSError("touch path not found")
    return touch_path


def forget_matching(
    state_dirs: tuple[Path, ...], marker_name: str, current_path: Path, path: Path
) -> None:
    try:
        content, _ = read_private(current_path)
        _, _, touched = parse_current(content)
    except (OSError, ValueError):
        return
    if touched != path:
        return
    _remove_accessible_markers(state_dirs, marker_name)
    current_path.unlink(missing_ok=True)


def _current_content(token: bytes, marker: Path, touch_path: Path) -> bytes:
    encoded_path = base64.b64encode(os.fsencode(marker))
    encoded_touch = base64.b64encode(os.fsencode(touch_path))
    return token + b"\n" + encoded_path + b"\n" + encoded_touch


def parse_current(content: bytes) -> tuple[bytes, Path, Path]:
    parts = content.split(b"\n")
    if len(parts) != 3 or not KEY_PATTERN.fullmatch(parts[0].decode("ascii", "ignore")):
        raise ValueError("invalid current record")
    marker_bytes = base64.b64decode(parts[1], validate=True)
    touch_bytes = base64.b64decode(parts[2], validate=True)
    return parts[0], Path(os.fsdecode(marker_bytes)), Path(os.fsdecode(touch_bytes))


def _remove_accessible_markers(
    state_dirs: tuple[Path, ...], marker_name: str, *, except_path: Path | None = None
) -> None:
    for state_dir in state_dirs:
        marker = state_dir / marker_name
        if except_path is not None and marker == except_path:
            continue
        try:
            marker.unlink()
        except OSError:
            continue
