# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/ledger_prune.py.tmpl
# Regenerate with: just hooks
"""Drop touch records that are too old, too many, or half written."""

from __future__ import annotations

import heapq
import secrets
import time
from contextlib import suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ledger_files import read_private
from ledger_records import KEY_PATTERN, parse_current

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True)
class _LiveRecord:
    key: str
    current: Path
    marker: Path
    modified_ns: int


def prune(
    control_dir: Path,
    state_dirs: tuple[Path, ...],
    ttl: int,
    max_records: int,
) -> None:
    """Keep the newest live records and remove every other marker."""
    cutoff_ns = time.time_ns() - ttl * 1_000_000_000
    live = [
        record
        for current in _entries(control_dir)
        if (record := _live_record(current, state_dirs, cutoff_ns)) is not None
    ]
    evicted = heapq.nsmallest(
        max(0, len(live) - max_records),
        live,
        key=lambda record: (record.modified_ns, record.key),
    )
    for record in evicted:
        _discard(record.marker, record.current)
    kept = {record.marker for record in live if record not in evicted}
    for state_dir in state_dirs:
        for marker in _entries(state_dir):
            if KEY_PATTERN.fullmatch(marker.name) and marker not in kept:
                _discard(marker)


def _entries(folder: Path) -> tuple[Path, ...]:
    try:
        return tuple(folder.iterdir())
    except OSError:
        return ()


def _discard(*paths: Path) -> None:
    for path in paths:
        with suppress(OSError):
            path.unlink()


def _live_record(
    current: Path, state_dirs: tuple[Path, ...], cutoff_ns: int
) -> _LiveRecord | None:
    """Return the record when its marker still matches; discard it when it does not."""
    key = current.name.removesuffix(".current")
    if current.suffix != ".current" or not KEY_PATTERN.fullmatch(key):
        return None
    try:
        content, modified_ns = read_private(current)
        token, stored_marker, _ = parse_current(content)
    except (OSError, ValueError):
        _discard_expired(current, cutoff_ns)
        return None
    marker = _validated_marker_path(stored_marker, key, state_dirs)
    if marker is None:
        return None
    if modified_ns < cutoff_ns or not secrets.compare_digest(_token(marker), token):
        _discard(marker, current)
        return None
    return _LiveRecord(key, current, marker, modified_ns)


def _discard_expired(current: Path, cutoff_ns: int) -> None:
    """Remove an unreadable record only once it is past its time."""
    with suppress(OSError):
        if current.lstat().st_mtime_ns < cutoff_ns:
            current.unlink()


def _token(marker: Path) -> bytes:
    try:
        return read_private(marker)[0]
    except OSError:
        return b""


def _validated_marker_path(
    marker: Path, key: str, state_dirs: tuple[Path, ...]
) -> Path | None:
    if marker.name != key:
        return None
    parent = marker.parent.resolve(strict=False)
    if parent not in state_dirs:
        return None
    return parent / key
