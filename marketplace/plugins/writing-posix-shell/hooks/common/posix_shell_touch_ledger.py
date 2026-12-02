# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/touch_ledger.py.tmpl
# Regenerate with: just hooks
"""Record and atomically consume per-host POSIX shell-edit session markers."""

from __future__ import annotations

import base64
import fcntl
import hashlib
import heapq
import importlib.util
import json
import os
import re
import secrets
import stat
import sys
import tempfile
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path


def _session_id(event: object, host: str) -> str:
    if host == "grok":
        match event:
            case {"sessionId": str(value)} if value:
                return value
            case _:
                pass
        fallback = os.environ.get("GROK_SESSION_ID", "")
        if fallback:
            return fallback
    elif host in {"claude", "codex"}:
        match event:
            case {"session_id": str(value)} if value:
                return value
            case _:
                pass
    raise ValueError("missing session identifier")


def _private_temp_root() -> Path:
    return Path(tempfile.gettempdir()) / f"writing-posix-shell-{os.getuid()}"


def _runtime_state_dir() -> Path:
    runtime_root = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_root:
        return Path(runtime_root) / "writing-posix-shell" / "posix-shell-touches"
    return _private_temp_root() / "posix-shell-touches"


def _state_dirs(host: str) -> tuple[Path, ...]:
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


def _marker_name(repo: Path, host: str, session: str) -> str:
    resolved_repo = repo.resolve(strict=True)
    material = "\0".join((host, str(resolved_repo), session)).encode()
    return hashlib.sha256(material).hexdigest()


def _control_dir() -> Path:
    override = os.environ.get("WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR")
    if override:
        return Path(override).resolve(strict=False)
    return _private_temp_root() / "touch-control"


def _validate_private_file(descriptor: int) -> os.stat_result:
    metadata = os.fstat(descriptor)
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid():
        raise OSError("ledger artifact is not a private owned regular file")
    return metadata


def _write_all(descriptor: int, content: bytes) -> None:
    offset = 0
    while offset < len(content):
        written = os.write(descriptor, content[offset:])
        if written <= 0:
            raise OSError("incomplete ledger write")
        offset += written


def _replace_private(path: Path, content: bytes) -> None:
    temporary = path.parent / f".{path.name}.{secrets.token_hex(16)}.tmp"
    try:
        descriptor = os.open(
            temporary,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
            0o600,
        )
        try:
            _validate_private_file(descriptor)
            os.fchmod(descriptor, 0o600)
            _write_all(descriptor, content)
        finally:
            os.close(descriptor)
        temporary.replace(path)
    except OSError:
        with suppress(OSError):
            temporary.unlink()
        raise


def _read_private(path: Path) -> tuple[bytes, int]:
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        metadata = _validate_private_file(descriptor)
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(descriptor, 4096)
            if not chunk:
                break
            total += len(chunk)
            if total > 16384:
                raise OSError("ledger artifact is too large")
            chunks.append(chunk)
        return b"".join(chunks), metadata.st_mtime_ns
    finally:
        os.close(descriptor)


def _acquire_lock() -> tuple[int, Path]:
    control_dir = _control_dir()
    control_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    control_dir.chmod(0o700)
    lock_path = control_dir / "ledger.lock"
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        _validate_private_file(descriptor)
        os.fchmod(descriptor, 0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
    except OSError:
        os.close(descriptor)
        raise
    return descriptor, control_dir


_KEY_PATTERN = re.compile(r"[0-9a-f]{64}")
_MAX_RECORDS = 256
_SOURCE_SUFFIXES = {".sh"}
_FILE_PREDICATE = "hooks/common/file_predicate.py"


def _accepts_file(repo: Path, path: Path) -> bool:
    if not _FILE_PREDICATE:
        return path.is_file() and path.suffix in _SOURCE_SUFFIXES
    plugin = Path(__file__).resolve().parents[2]
    predicate = (plugin / _FILE_PREDICATE).resolve(strict=True)
    predicate.relative_to(plugin)
    spec = importlib.util.spec_from_file_location("_hook_file_predicate", predicate)
    if spec is None or spec.loader is None:
        raise ValueError("missing file predicate")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result: object = module.accepts_file(repo, path)
    return result is True


def _forget_matching(
    state_dirs: tuple[Path, ...], marker_name: str, current_path: Path, path: Path
) -> None:
    try:
        content, _ = _read_private(current_path)
        _, _, touched = _parse_current(content)
    except (OSError, ValueError):
        return
    if touched != path:
        return
    _remove_accessible_markers(state_dirs, marker_name)
    current_path.unlink(missing_ok=True)


def _event_path(event: object, repo: Path) -> Path:
    match event:
        case {"tool_input": {"file_path": str(value)}} if value and "\0" not in value:
            return Path(os.path.normpath(repo / value))
        case _:
            raise ValueError("missing file path")


@dataclass(frozen=True)
class _EligibleRecord:
    key: str
    current: Path
    marker: Path
    modified_ns: int


def _current_content(token: bytes, marker: Path, touch_path: Path) -> bytes:
    encoded_path = base64.b64encode(os.fsencode(marker))
    encoded_touch = base64.b64encode(os.fsencode(touch_path))
    return token + b"\n" + encoded_path + b"\n" + encoded_touch


def _parse_current(content: bytes) -> tuple[bytes, Path, Path]:
    parts = content.split(b"\n")
    if len(parts) != 3 or not _KEY_PATTERN.fullmatch(
        parts[0].decode("ascii", "ignore")
    ):
        raise ValueError("invalid current record")
    marker_bytes = base64.b64decode(parts[1], validate=True)
    touch_bytes = base64.b64decode(parts[2], validate=True)
    return parts[0], Path(os.fsdecode(marker_bytes)), Path(os.fsdecode(touch_bytes))


def _validated_marker_path(
    marker: Path, key: str, state_dirs: tuple[Path, ...]
) -> Path | None:
    if marker.name != key:
        return None
    parent = marker.parent.resolve(strict=False)
    if parent not in state_dirs:
        return None
    return parent / key


def _ttl_seconds() -> int:
    raw = os.environ.get("WRITING_POSIX_SHELL_TOUCH_TTL_SECONDS", "604800")
    ttl = int(raw)
    if ttl <= 0 or ttl > 315_360_000:
        raise ValueError("invalid touch TTL")
    return ttl


def _max_records() -> int:
    raw = os.environ.get("WRITING_POSIX_SHELL_TOUCH_MAX_RECORDS", str(_MAX_RECORDS))
    if re.fullmatch(r"[1-9][0-9]*", raw) is None:
        raise ValueError("invalid touch record limit")
    maximum = int(raw)
    if maximum > _MAX_RECORDS:
        raise ValueError("invalid touch record limit")
    return maximum


def _prune(
    control_dir: Path,
    state_dirs: tuple[Path, ...],
    ttl: int,
    max_records: int,
) -> None:
    cutoff_ns = time.time_ns() - ttl * 1_000_000_000
    eligible: list[_EligibleRecord] = []
    try:
        control_entries = tuple(control_dir.iterdir())
    except OSError:
        control_entries = ()
    for current in control_entries:
        if current.suffix != ".current":
            continue
        key = current.name.removesuffix(".current")
        if not _KEY_PATTERN.fullmatch(key):
            continue
        try:
            content, modified_ns = _read_private(current)
            current_token, stored_marker, _ = _parse_current(content)
        except (OSError, ValueError):
            try:
                metadata = current.lstat()
            except OSError:
                continue
            if metadata.st_mtime_ns < cutoff_ns:
                with suppress(OSError):
                    current.unlink()
            continue
        marker = _validated_marker_path(stored_marker, key, state_dirs)
        if marker is None:
            continue
        try:
            marker_token, _ = _read_private(marker)
        except OSError:
            marker_token = b""
        if modified_ns < cutoff_ns or not secrets.compare_digest(
            marker_token, current_token
        ):
            with suppress(OSError):
                marker.unlink()
            with suppress(OSError):
                current.unlink()
            continue
        eligible.append(
            _EligibleRecord(
                key=key,
                current=current,
                marker=marker,
                modified_ns=modified_ns,
            )
        )

    eviction_count = max(0, len(eligible) - max_records)
    evicted = heapq.nsmallest(
        eviction_count,
        eligible,
        key=lambda record: (record.modified_ns, record.key),
    )
    evicted_currents = {record.current for record in evicted}
    for record in evicted:
        with suppress(OSError):
            record.marker.unlink()
        with suppress(OSError):
            record.current.unlink()

    active_markers = {
        record.marker for record in eligible if record.current not in evicted_currents
    }
    for state_dir in state_dirs:
        try:
            entries = tuple(state_dir.iterdir())
        except OSError:
            continue
        for marker in entries:
            if not _KEY_PATTERN.fullmatch(marker.name) or marker in active_markers:
                continue
            with suppress(OSError):
                marker.unlink()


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


def _record(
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
            _replace_private(marker, token)
        except OSError:
            continue
        selected = marker
        break
    if selected is None:
        raise OSError("no usable touch state directory")
    _remove_accessible_markers(state_dirs, marker_name, except_path=selected)
    try:
        _replace_private(current_path, _current_content(token, selected, touch_path))
    except OSError:
        with suppress(OSError):
            selected.unlink()
        raise


def _consume(
    state_dirs: tuple[Path, ...], marker_name: str, current_path: Path
) -> Path:
    touch_path: Path | None = None
    try:
        current_content, _ = _read_private(current_path)
        current_token, _, touch_path = _parse_current(current_content)
    except (OSError, ValueError):
        current_token = b""
    found = False
    for state_dir in state_dirs:
        marker = state_dir / marker_name
        try:
            marker_token, _ = _read_private(marker)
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


def _touch_path(event: object, repo: Path) -> Path:
    resolved_repo = repo.resolve(strict=True)
    match event:
        case {"tool_input": {"file_path": str(value)}}:
            pass
        case _:
            return resolved_repo
    try:
        candidate = Path(value).resolve(strict=True)
    except (OSError, RuntimeError):
        return resolved_repo
    is_source_file = _accepts_file(resolved_repo, candidate)
    if not is_source_file and not candidate.is_dir():
        return resolved_repo
    if candidate != resolved_repo and resolved_repo not in candidate.parents:
        return resolved_repo
    return candidate


def main() -> int:
    try:
        operation, repo_arg = sys.argv[1:3]
        host = os.environ.get("WRITING_POSIX_SHELL_HOOK_HOST", "")
        if not host:
            raise ValueError("missing host")
        event: object = json.loads(sys.stdin.read())
        repo = Path(repo_arg)
        marker_name = _marker_name(repo, host, _session_id(event, host))
        state_dirs = _state_dirs(host)
        ttl = _ttl_seconds()
        max_records = _max_records()
        lock_descriptor, control_dir = _acquire_lock()
        try:
            current_path = control_dir / f"{marker_name}.current"
            if _FILE_PREDICATE and operation in {"record", "forget"}:
                path = _event_path(event, repo.resolve(strict=True))
                path.relative_to(repo.resolve(strict=True))
                if operation == "forget" or not _accepts_file(repo, path):
                    _forget_matching(state_dirs, marker_name, current_path, path)
                    return 0
                _record(state_dirs, marker_name, current_path, path)
                _prune(control_dir, state_dirs, ttl, max_records)
            elif operation == "record":
                _record(state_dirs, marker_name, current_path, _touch_path(event, repo))
                _prune(control_dir, state_dirs, ttl, max_records)
            elif operation == "consume":
                _prune(control_dir, state_dirs, ttl, max_records)
                touched = _consume(state_dirs, marker_name, current_path)
                if _FILE_PREDICATE and not _accepts_file(repo, touched):
                    raise ValueError("touch is no longer owned")
                print(touched)
            else:
                raise ValueError("unsupported operation")
        finally:
            os.close(lock_descriptor)
    except (
        AttributeError,
        ImportError,
        IndexError,
        json.JSONDecodeError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
