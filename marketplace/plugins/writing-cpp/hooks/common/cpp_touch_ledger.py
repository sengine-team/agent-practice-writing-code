# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/touch_ledger.py.tmpl
# Regenerate with: just hooks
"""Record and atomically consume per-host C++-edit session markers."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ledger_files import acquire_lock
from ledger_prune import prune
from ledger_records import consume, forget_matching, record
from ledger_settings import control_dir, max_records, state_dirs_for, ttl_seconds

_SOURCE_SUFFIXES = {".cpp", ".cc", ".cxx", ".c++", ".hpp", ".hh", ".hxx", ".h", ".ipp", ".tpp", ".cppm", ".ixx"}
_FILE_PREDICATE = ""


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


def _marker_name(repo: Path, host: str, session: str) -> str:
    resolved_repo = repo.resolve(strict=True)
    material = "\0".join((host, str(resolved_repo), session)).encode()
    return hashlib.sha256(material).hexdigest()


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


def _event_path(event: object, repo: Path) -> Path:
    match event:
        case {"tool_input": {"file_path": str(value)}} if value and "\0" not in value:
            return Path(os.path.normpath(repo / value))
        case _:
            raise ValueError("missing file path")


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
        host = os.environ.get("WRITING_CPP_HOOK_HOST", "")
        if not host:
            raise ValueError("missing host")
        event: object = json.loads(sys.stdin.read())
        repo = Path(repo_arg)
        marker_name = _marker_name(repo, host, _session_id(event, host))
        state_dirs = state_dirs_for(host)
        ttl = ttl_seconds()
        record_limit = max_records()
        control = control_dir()
        lock_descriptor = acquire_lock(control)
        try:
            current_path = control / f"{marker_name}.current"
            if _FILE_PREDICATE and operation in {"record", "forget"}:
                path = _event_path(event, repo.resolve(strict=True))
                path.relative_to(repo.resolve(strict=True))
                if operation == "forget" or not _accepts_file(repo, path):
                    forget_matching(state_dirs, marker_name, current_path, path)
                    return 0
                record(state_dirs, marker_name, current_path, path)
                prune(control, state_dirs, ttl, record_limit)
            elif operation == "record":
                record(state_dirs, marker_name, current_path, _touch_path(event, repo))
                prune(control, state_dirs, ttl, record_limit)
            elif operation == "consume":
                prune(control, state_dirs, ttl, record_limit)
                touched = consume(state_dirs, marker_name, current_path)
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
