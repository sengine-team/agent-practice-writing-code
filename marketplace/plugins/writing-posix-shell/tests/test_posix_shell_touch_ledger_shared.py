# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/touch_ledger_tests.py.tmpl
# Regenerate with: just hooks
"""Tests for the one-shot POSIX shell-touch session ledger."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, NamedTuple

import pytest
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

_LEDGER = PLUGIN_DIR / "hooks" / "common" / "posix_shell_touch_ledger.py"
# Every suffix this plugin's hooks treat as source. The two touch-path
# tests below run one case per suffix, in a stable order, so a plugin with
# several source extensions exercises all of them and a plugin with one
# simply runs once.
_SOURCE_SUFFIXES = sorted({".sh"})
# The shell plugins record a touch only for a file their classifier owns, and reject an
# event that names no file. Their rendering sets a predicate; the others leave it empty,
# and a touch there may name any source suffix or no file at all.
_HAS_PREDICATE = bool("hooks/common/file_predicate.py")
_OWNED_BODIES = {
    "bash": "#!/bin/bash\nset -euo pipefail\n",
    "posix": "#!/bin/sh\nset -eu\n",
}
_OWNED_BODY = _OWNED_BODIES.get("posix", "")


def _owned_file(repo: Path) -> Path:
    """A source file this plugin's classifier owns, created inside *repo* on first use."""
    path = repo / f"owned{_SOURCE_SUFFIXES[0]}"
    if not path.exists():
        path.write_text(_OWNED_BODY, encoding="utf-8")
    return path


def _payload(repo: Path, event: object, *, names_file: bool = True) -> object:
    """The hook payload; a predicate plugin needs it to name an owned file to record."""
    payload: object = {} if event is None else event
    if _HAS_PREDICATE and names_file and isinstance(payload, dict):
        if "tool_input" not in payload:
            payload = {
                **payload,
                "tool_input": {"file_path": str(_owned_file(repo))},
            }
    return payload


def _expected_touch(repo: Path) -> str:
    """What `consume` prints after a record whose event named no file of its own."""
    return str(_owned_file(repo).resolve() if _HAS_PREDICATE else repo.resolve())


def _run(
    operation: str,
    repo: Path,
    state: Path,
    *,
    host: str = "claude",
    event: object = None,
    extra_env: dict[str, str] | None = None,
    names_file: bool = True,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.update(
        {
            "WRITING_POSIX_SHELL_HOOK_HOST": host,
            "WRITING_POSIX_SHELL_TOUCH_STATE_DIR": str(state),
        }
    )
    if extra_env:
        env.update(extra_env)
    payload = _payload(repo, event, names_file=names_file)
    return subprocess.run(
        ["python3", str(_LEDGER), operation, str(repo)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
    )


def _snapshot_tree(root: Path) -> dict[str, tuple[bytes, int]]:
    if not root.exists():
        return {}
    return {
        str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_record_then_consume_is_one_shot(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    repo.mkdir()
    event = {"session_id": "session-one"}

    assert _run("record", repo, state, event=event).returncode == 0
    assert _run("consume", repo, state, event=event).returncode == 0
    assert _run("consume", repo, state, event=event).returncode != 0


def test_key_isolates_host_repo_and_session(tmp_path: Path) -> None:
    first_repo = tmp_path / "first"
    second_repo = tmp_path / "second"
    state = tmp_path / "state"
    first_repo.mkdir()
    second_repo.mkdir()
    event = {"session_id": "same-session"}
    assert _run("record", first_repo, state, event=event).returncode == 0

    assert _run("consume", second_repo, state, event=event).returncode != 0
    assert _run("consume", first_repo, state, host="codex", event=event).returncode != 0
    assert (
        _run(
            "consume", first_repo, state, event={"session_id": "other-session"}
        ).returncode
        != 0
    )
    assert _run("consume", first_repo, state, event=event).returncode == 0


def test_grok_session_environment_fallback(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    repo.mkdir()
    env = {"GROK_SESSION_ID": "grok-fallback"}
    assert _run("record", repo, state, host="grok", extra_env=env).returncode == 0
    assert _run("consume", repo, state, host="grok", extra_env=env).returncode == 0


def test_grok_session_environment_does_not_enable_other_hosts(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    repo.mkdir()
    env = {"GROK_SESSION_ID": "grok-only"}

    assert _run("record", repo, state, host="claude", extra_env=env).returncode != 0
    assert _run("record", repo, state, host="codex", extra_env=env).returncode != 0
    assert not state.exists()


@pytest.mark.parametrize(
    ("host", "wrong_event"),
    [
        ("claude", {"sessionId": "camel-case"}),
        ("codex", {"sessionId": "camel-case"}),
        ("grok", {"session_id": "snake-case"}),
    ],
)
def test_each_host_accepts_only_its_native_session_field(
    tmp_path: Path, host: str, wrong_event: dict[str, str]
) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    repo.mkdir()

    assert _run("record", repo, state, host=host, event=wrong_event).returncode != 0
    assert not state.exists()


def test_state_uses_hashes_and_private_modes(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    control = tmp_path / "control"
    repo.mkdir()
    raw_session = "raw/session identifier"
    assert (
        _run(
            "record",
            repo,
            state,
            event={"session_id": raw_session},
            extra_env={"WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR": str(control)},
        ).returncode
        == 0
    )

    markers = list(state.iterdir())
    assert len(markers) == 1
    assert raw_session not in markers[0].name
    assert stat.S_IMODE(state.stat().st_mode) == 0o700
    assert stat.S_IMODE(markers[0].stat().st_mode) == 0o600
    assert stat.S_IMODE(control.stat().st_mode) == 0o700
    assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in control.iterdir())


def test_exactly_one_concurrent_consume_succeeds(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    repo.mkdir()
    event = {"session_id": "race"}
    assert _run("record", repo, state, event=event).returncode == 0

    def consume(_: int) -> int:
        return _run("consume", repo, state, event=event).returncode

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(
            executor.map(
                consume,
                range(8),
            )
        )

    assert results.count(0) == 1


def test_missing_malformed_or_empty_identity_does_not_record(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    repo.mkdir()
    env = os.environ.copy()
    env.update(
        {
            "WRITING_POSIX_SHELL_HOOK_HOST": "claude",
            "WRITING_POSIX_SHELL_TOUCH_STATE_DIR": str(state),
        }
    )
    malformed = subprocess.run(
        ["python3", str(_LEDGER), "record", str(repo)],
        input="{",
        capture_output=True,
        text=True,
        env=env,
    )
    assert malformed.returncode != 0
    assert _run("record", repo, state, event={"session_id": ""}).returncode != 0
    assert _run("record", repo, state, event={"session_id": 42}).returncode != 0
    assert not state.exists() or list(state.iterdir()) == []


def test_unavailable_host_data_falls_back_to_runtime_dir(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    blocked_plugin_data = tmp_path / "plugin-data-is-a-file"
    blocked_plugin_data.write_text("blocked\n", encoding="utf-8")
    runtime = tmp_path / "runtime"
    env = {
        **os.environ,
        "WRITING_POSIX_SHELL_HOOK_HOST": "codex",
        "PLUGIN_DATA": str(blocked_plugin_data),
        "XDG_RUNTIME_DIR": str(runtime),
    }
    env.pop("WRITING_POSIX_SHELL_TOUCH_STATE_DIR", None)
    env.pop("WRITING_POSIX_SHELL_PLUGIN_DATA_DIR", None)
    env.pop("CLAUDE_PLUGIN_DATA", None)

    result = subprocess.run(
        ["python3", str(_LEDGER), "record", str(repo)],
        input=json.dumps(_payload(repo, {"session_id": "fallback"})),
        capture_output=True,
        text=True,
        env=env,
    )

    assert result.returncode == 0
    own_state = runtime / "writing-posix-shell" / "posix-shell-touches"
    assert len(list(own_state.iterdir())) == 1


def _record_with_discovery_env(
    repo: Path, *, host: str, environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return _run_with_discovery_env("record", repo, host=host, environment=environment)


def _run_with_discovery_env(
    operation: str,
    repo: Path,
    *,
    host: str,
    environment: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key
        not in {
            "WRITING_POSIX_SHELL_TOUCH_STATE_DIR",
            "WRITING_POSIX_SHELL_PLUGIN_DATA_DIR",
            "CLAUDE_PLUGIN_DATA",
            "PLUGIN_DATA",
            "GROK_PLUGIN_DATA",
            "XDG_RUNTIME_DIR",
        }
    }
    env.update(environment)
    env["WRITING_POSIX_SHELL_HOOK_HOST"] = host
    event = _payload(
        repo,
        {"sessionId": "discovery"} if host == "grok" else {"session_id": "discovery"},
    )
    return subprocess.run(
        ["python3", str(_LEDGER), operation, str(repo)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env=env,
    )


@pytest.mark.parametrize(
    ("host", "environment", "expected_root"),
    [
        ("claude", {"CLAUDE_PLUGIN_DATA": "claude-data"}, "claude-data"),
        (
            "codex",
            {"PLUGIN_DATA": "codex-data", "CLAUDE_PLUGIN_DATA": "compat-data"},
            "codex-data",
        ),
        (
            "grok",
            {"GROK_PLUGIN_DATA": "grok-data", "CLAUDE_PLUGIN_DATA": "compat-data"},
            "grok-data",
        ),
    ],
)
def test_host_plugin_data_precedes_runtime(
    tmp_path: Path,
    host: str,
    environment: dict[str, str],
    expected_root: str,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    resolved_environment = {
        key: str(tmp_path / value) for key, value in environment.items()
    }
    resolved_environment["XDG_RUNTIME_DIR"] = str(tmp_path / "runtime")

    result = _record_with_discovery_env(
        repo,
        host=host,
        environment=resolved_environment,
    )

    expected = tmp_path / expected_root / "posix-shell-touches"
    assert result.returncode == 0
    assert len(list(expected.iterdir())) == 1
    assert not (tmp_path / "runtime").exists()


def test_explicit_state_override_precedes_plugin_data(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    override = tmp_path / "override"
    plugin_data = tmp_path / "plugin-data"

    result = _record_with_discovery_env(
        repo,
        host="codex",
        environment={
            "WRITING_POSIX_SHELL_TOUCH_STATE_DIR": str(override),
            "PLUGIN_DATA": str(plugin_data),
        },
    )

    assert result.returncode == 0
    assert len(list(override.iterdir())) == 1
    assert not plugin_data.exists()


def test_compat_plugin_data_follows_unusable_native_candidate(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    blocked = tmp_path / "blocked-native"
    blocked.write_text("blocked\n", encoding="utf-8")
    compat = tmp_path / "compat"

    result = _record_with_discovery_env(
        repo,
        host="codex",
        environment={
            "PLUGIN_DATA": str(blocked),
            "CLAUDE_PLUGIN_DATA": str(compat),
            "XDG_RUNTIME_DIR": str(tmp_path / "runtime"),
        },
    )

    assert result.returncode == 0
    assert len(list((compat / "posix-shell-touches").iterdir())) == 1
    assert not (tmp_path / "runtime").exists()


def test_symlinked_plugin_data_alias_is_one_state_candidate(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    plugin_data = tmp_path / "plugin-data"
    plugin_data.mkdir()
    alias = tmp_path / "plugin-data-alias"
    alias.symlink_to(plugin_data, target_is_directory=True)
    environment = {
        "PLUGIN_DATA": str(alias),
        "CLAUDE_PLUGIN_DATA": str(plugin_data),
        "XDG_RUNTIME_DIR": str(tmp_path / "runtime"),
    }

    record = _run_with_discovery_env(
        "record", repo, host="codex", environment=environment
    )
    first = _run_with_discovery_env(
        "consume", repo, host="codex", environment=environment
    )
    second = _run_with_discovery_env(
        "consume", repo, host="codex", environment=environment
    )

    assert record.returncode == 0
    assert first.returncode == 0
    assert second.returncode != 0


def test_fallback_then_preferred_record_has_one_effective_marker(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    plugin_data = tmp_path / "plugin-data"
    plugin_data.write_text("blocked\n", encoding="utf-8")
    environment = {
        "PLUGIN_DATA": str(plugin_data),
        "XDG_RUNTIME_DIR": str(tmp_path / "runtime"),
    }
    assert (
        _run_with_discovery_env(
            "record", repo, host="codex", environment=environment
        ).returncode
        == 0
    )
    plugin_data.unlink()
    assert (
        _run_with_discovery_env(
            "record", repo, host="codex", environment=environment
        ).returncode
        == 0
    )

    first = _run_with_discovery_env(
        "consume", repo, host="codex", environment=environment
    )
    second = _run_with_discovery_env(
        "consume", repo, host="codex", environment=environment
    )

    assert first.returncode == 0
    assert second.returncode != 0


def test_preferred_then_fallback_transition_does_not_revive_stale_marker(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    preferred = tmp_path / "preferred"
    runtime = tmp_path / "runtime"
    preferred_environment = {
        "PLUGIN_DATA": str(preferred),
        "XDG_RUNTIME_DIR": str(runtime),
    }
    assert (
        _run_with_discovery_env(
            "record", repo, host="codex", environment=preferred_environment
        ).returncode
        == 0
    )
    blocked = tmp_path / "blocked"
    blocked.write_text("blocked\n", encoding="utf-8")
    fallback_environment = {
        "PLUGIN_DATA": str(blocked),
        "XDG_RUNTIME_DIR": str(runtime),
    }
    assert (
        _run_with_discovery_env(
            "record", repo, host="codex", environment=fallback_environment
        ).returncode
        == 0
    )
    assert (
        _run_with_discovery_env(
            "consume", repo, host="codex", environment=fallback_environment
        ).returncode
        == 0
    )

    stale = _run_with_discovery_env(
        "consume", repo, host="codex", environment=preferred_environment
    )

    assert stale.returncode != 0


def test_concurrent_record_and_consume_leave_at_most_one_marker(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    repo.mkdir()
    event = {"session_id": "record-consume-race"}
    assert _run("record", repo, state, event=event).returncode == 0

    def invoke(operation: str) -> int:
        return _run(operation, repo, state, event=event).returncode

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                invoke,
                ("record", "consume"),
            )
        )
    remaining = [
        _run("consume", repo, state, event=event).returncode,
        _run("consume", repo, state, event=event).returncode,
    ]

    assert results[0] == 0
    assert remaining.count(0) <= 1


@pytest.mark.parametrize("artifact", ["marker", "current", "lock"])
def test_preexisting_symlink_never_writes_its_target(
    tmp_path: Path, artifact: str
) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    control = tmp_path / "control"
    repo.mkdir()
    event = {"session_id": "symlink-defense"}
    env = {"WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR": str(control)}
    assert _run("record", repo, state, event=event, extra_env=env).returncode == 0
    marker = next(state.iterdir())
    current = next(path for path in control.iterdir() if path.suffix == ".current")
    assert _run("consume", repo, state, event=event, extra_env=env).returncode == 0
    target = tmp_path / f"{artifact}-target"
    target.write_text("DO NOT TOUCH\n", encoding="utf-8")
    if artifact == "marker":
        marker.symlink_to(target)
    elif artifact == "current":
        current.symlink_to(target)
    else:
        lock = control / "ledger.lock"
        if lock.exists():
            lock.unlink()
        lock.symlink_to(target)

    result = _run("record", repo, state, event=event, extra_env=env)

    assert target.read_text(encoding="utf-8") == "DO NOT TOUCH\n"
    if artifact == "lock":
        assert result.returncode != 0
    else:
        assert result.returncode == 0
        assert _run("consume", repo, state, event=event, extra_env=env).returncode == 0


def test_stale_state_is_pruned_but_fresh_state_is_retained(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    control = tmp_path / "control"
    repo.mkdir()
    env = {
        "WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR": str(control),
        "WRITING_POSIX_SHELL_TOUCH_TTL_SECONDS": "60",
    }
    stale_event = {"session_id": "stale"}
    fresh_event = {"session_id": "fresh"}
    assert _run("record", repo, state, event=stale_event, extra_env=env).returncode == 0
    stale_marker = next(state.iterdir())
    stale_current = next(
        path for path in control.iterdir() if path.suffix == ".current"
    )
    old = 1
    os.utime(stale_marker, (old, old))
    os.utime(stale_current, (old, old))
    assert _run("record", repo, state, event=fresh_event, extra_env=env).returncode == 0

    assert not stale_marker.exists()
    assert not stale_current.exists()
    assert (
        _run("consume", repo, state, event=fresh_event, extra_env=env).returncode == 0
    )


def test_global_lock_file_count_stays_bounded(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    control = tmp_path / "control"
    repo.mkdir()
    env = {"WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR": str(control)}
    for index in range(20):
        event = {"session_id": f"session-{index}"}
        assert _run("record", repo, state, event=event, extra_env=env).returncode == 0
        assert _run("consume", repo, state, event=event, extra_env=env).returncode == 0

    assert [path.name for path in control.iterdir() if path.suffix == ".lock"] == [
        "ledger.lock"
    ]


def test_fresh_orphan_marker_is_pruned(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    control = tmp_path / "control"
    repo.mkdir()
    state.mkdir()
    orphan = state / ("a" * 64)
    orphan.write_text("orphan", encoding="utf-8")
    env = {
        "WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR": str(control),
        "WRITING_POSIX_SHELL_TOUCH_TTL_SECONDS": "60",
    }

    result = _run("record", repo, state, event={"session_id": "fresh"}, extra_env=env)

    assert result.returncode == 0
    assert not orphan.exists()


def test_record_limit_evicts_only_the_oldest_eligible_session(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    control = tmp_path / "control"
    repo.mkdir()
    env = {
        "WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR": str(control),
        "WRITING_POSIX_SHELL_TOUCH_MAX_RECORDS": "2",
    }
    events = [{"session_id": f"session-{index}"} for index in range(3)]
    base = time.time_ns() - 5_000_000_000
    known_currents: set[Path] = set()
    for index, event in enumerate(events):
        assert _run("record", repo, state, event=event, extra_env=env).returncode == 0
        currents = {path for path in control.iterdir() if path.suffix == ".current"}
        created = currents - known_currents
        assert len(created) == 1
        timestamp = base + index * 1_000_000_000
        os.utime(next(iter(created)), ns=(timestamp, timestamp))
        known_currents = currents

    assert len(list(state.iterdir())) == 2
    assert len([path for path in control.iterdir() if path.suffix == ".current"]) == 2
    assert _run("consume", repo, state, event=events[0], extra_env=env).returncode != 0
    assert _run("consume", repo, state, event=events[1], extra_env=env).returncode == 0
    assert _run("consume", repo, state, event=events[2], extra_env=env).returncode == 0


def test_default_record_limit_is_256(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("WRITING_POSIX_SHELL_TOUCH_MAX_RECORDS", raising=False)
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    control = tmp_path / "control"
    repo.mkdir()
    env = {"WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR": str(control)}

    for index in range(257):
        event = {"session_id": f"session-{index}"}
        assert _run("record", repo, state, event=event, extra_env=env).returncode == 0

    assert len([path for path in control.iterdir() if path.suffix == ".current"]) == 256
    assert len(list(state.iterdir())) == 256


def test_equal_mtime_record_limit_uses_key_as_deterministic_tie_breaker(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    control = tmp_path / "control"
    repo.mkdir()
    env = {
        "WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR": str(control),
        "WRITING_POSIX_SHELL_TOUCH_MAX_RECORDS": "2",
    }
    for session_id in ("tie-a", "tie-b"):
        assert (
            _run(
                "record",
                repo,
                state,
                event={"session_id": session_id},
                extra_env=env,
            ).returncode
            == 0
        )
    currents = sorted(path for path in control.iterdir() if path.suffix == ".current")
    equal_mtime = time.time_ns() - 1_000_000_000
    for current in currents:
        os.utime(current, ns=(equal_mtime, equal_mtime))

    result = _run(
        "consume",
        repo,
        state,
        event={"session_id": "missing"},
        extra_env={**env, "WRITING_POSIX_SHELL_TOUCH_MAX_RECORDS": "1"},
    )

    assert result.returncode != 0
    remaining = [path.name for path in control.iterdir() if path.suffix == ".current"]
    assert remaining == [max(path.name for path in currents)]


@pytest.mark.parametrize(
    "limit",
    ["", "0", "-1", "+1", " 1", "1 ", "257", "100001", "not-a-number"],
)
def test_invalid_record_limit_fails_without_mutation(
    tmp_path: Path, limit: str
) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    control = tmp_path / "control"
    repo.mkdir()
    env = {"WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR": str(control)}
    retained = {"session_id": "retained"}
    assert _run("record", repo, state, event=retained, extra_env=env).returncode == 0
    state_before = _snapshot_tree(state)
    control_before = _snapshot_tree(control)

    result = _run(
        "record",
        repo,
        state,
        event={"session_id": "new"},
        extra_env={**env, "WRITING_POSIX_SHELL_TOUCH_MAX_RECORDS": limit},
    )

    assert result.returncode != 0
    assert _snapshot_tree(state) == state_before
    assert _snapshot_tree(control) == control_before


def test_record_limit_preserves_other_host_plugin_data(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    claude_state = tmp_path / "claude-state"
    codex_state = tmp_path / "codex-state"
    control = tmp_path / "control"
    repo.mkdir()
    env = {
        "WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR": str(control),
        "WRITING_POSIX_SHELL_TOUCH_MAX_RECORDS": "1",
    }
    claude_event = {"session_id": "claude-session"}
    codex_event = {"session_id": "codex-session"}

    assert (
        _run(
            "record",
            repo,
            claude_state,
            host="claude",
            event=claude_event,
            extra_env=env,
        ).returncode
        == 0
    )
    assert (
        _run(
            "record",
            repo,
            codex_state,
            host="codex",
            event=codex_event,
            extra_env=env,
        ).returncode
        == 0
    )
    assert (
        _run(
            "consume",
            repo,
            claude_state,
            host="claude",
            event=claude_event,
            extra_env=env,
        ).returncode
        == 0
    )
    assert (
        _run(
            "consume",
            repo,
            codex_state,
            host="codex",
            event=codex_event,
            extra_env=env,
        ).returncode
        == 0
    )


@pytest.mark.parametrize("ttl", ["", "0", "-1", "not-a-number"])
def test_invalid_ttl_fails_open_without_recording(tmp_path: Path, ttl: str) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    repo.mkdir()

    result = _run(
        "record",
        repo,
        state,
        event={"session_id": "invalid-ttl"},
        extra_env={"WRITING_POSIX_SHELL_TOUCH_TTL_SECONDS": ttl},
    )

    assert result.returncode != 0
    assert not state.exists()


# --- Cross-plugin isolation -------------------------------------------------
#
# Every language touch ledger is rendered from one template, so they share
# every line of logic. Sharing on-disk state as well would let an edit in one
# plugin silently satisfy another plugin's Stop advisory, so these tests prove
# no two ledgers ever meet in the same marker location.


_MANIFEST = PLUGIN_DIR.parent.parent / "shared" / "hooks" / "manifest.toml"
# The template that renders the ledgers. Its outputs, not the [plugins] token
# table, are the roster of plugins that actually have a ledger.
_LEDGER_TEMPLATE = "touch_ledger.py.tmpl"


class _SiblingLedger(NamedTuple):
    """Another plugin's touch ledger, as this suite needs to address it."""

    plugin: str
    env: str
    rel: str
    touches: str


def _ledger_outputs(manifest: dict[str, object]) -> dict[str, object]:
    """Map each plugin that gets a ledger to the path the manifest renders it to."""
    entries = manifest.get("files")
    assert isinstance(entries, list), f"{_MANIFEST} has no [[files]] entries"
    for entry in entries:
        assert isinstance(entry, dict), f"{_MANIFEST}: a [[files]] entry is not a table"
        if entry.get("template") != _LEDGER_TEMPLATE:
            continue
        outputs = entry.get("outputs")
        assert isinstance(outputs, dict), (
            f"{_MANIFEST}: the {_LEDGER_TEMPLATE} entry has no [files.outputs] table"
        )
        return outputs
    raise AssertionError(f"{_MANIFEST} declares no {_LEDGER_TEMPLATE} entry")


def _sibling_ledgers() -> tuple[_SiblingLedger, ...]:
    """Every plugin's ledger but this one's, read from the shared hook manifest.

    The manifest is the one place recording which plugins get a ledger, where
    each is rendered to, and the environment prefix and state-directory name
    it uses. It is the same file this suite is rendered from, so reading it
    keeps the table identical in every rendered suite and correct for any
    plugin whose ledger is added later.

    The roster comes from the ledger template's own outputs, which also carry
    each ledger's full relative path. ``[plugins]`` is only the token table: a
    plugin may be declared there for a subset of templates and have no ledger
    at all, so iterating it would invent siblings that do not exist. It is
    consulted here for ``ENV`` and ``TOUCHES`` alone.

    Pytest resolves parametrization at collection time, so the table is built
    at import.
    """
    with _MANIFEST.open("rb") as handle:
        parsed = tomllib.load(handle)
    plugins = parsed.get("plugins")
    assert isinstance(plugins, dict), f"{_MANIFEST} has no [plugins] table"
    siblings: list[_SiblingLedger] = []
    for name, rel in sorted(_ledger_outputs(parsed).items()):
        if name == "writing-posix-shell":
            continue
        tokens = plugins.get(name)
        assert isinstance(tokens, dict), (
            f"{_MANIFEST}: {_LEDGER_TEMPLATE} renders into {name}, "
            f"which has no [plugins.{name}] table"
        )
        siblings.append(
            _SiblingLedger(
                plugin=name,
                env=str(tokens["ENV"]),
                rel=str(rel),
                touches=str(tokens["TOUCHES"]),
            )
        )
    assert siblings, (
        f"{_MANIFEST} renders {_LEDGER_TEMPLATE} into no plugin besides writing-posix-shell"
    )
    return tuple(siblings)


_SIBLINGS = _sibling_ledgers()
_SIBLING_PARAMS = [pytest.param(sibling, id=sibling.plugin) for sibling in _SIBLINGS]
# Every ledger's environment prefix: this plugin's first, then each sibling's.
_ENV_PREFIXES = ("WRITING_POSIX_SHELL", *(sibling.env for sibling in _SIBLINGS))


def _sibling_ledger_path(sibling: _SiblingLedger) -> Path:
    """Where *sibling*'s ledger is rendered, as the manifest declares it."""
    return PLUGIN_DIR.parent / sibling.plugin / sibling.rel


def _isolation_env(host: str, tmp_path: Path) -> dict[str, str]:
    """A clean env in which every ledger falls back to its default state dir.

    Only ``XDG_RUNTIME_DIR`` and each plugin's control-dir override are
    pinned into *tmp_path*, so every ledger resolves its runtime-fallback
    state directory (``<plugin>/<language>-touches``) beneath one shared
    root -- the strongest test that they land in different places.
    """
    blocked = {"CLAUDE_PLUGIN_DATA", "PLUGIN_DATA", "GROK_PLUGIN_DATA"}
    for prefix in _ENV_PREFIXES:
        blocked.update(
            (
                f"{prefix}_TOUCH_STATE_DIR",
                f"{prefix}_PLUGIN_DATA_DIR",
                f"{prefix}_TOUCH_CONTROL_DIR",
            )
        )
    env = {key: value for key, value in os.environ.items() if key not in blocked}
    env["XDG_RUNTIME_DIR"] = str(tmp_path / "runtime")
    for prefix in _ENV_PREFIXES:
        env[f"{prefix}_HOOK_HOST"] = host
        env[f"{prefix}_TOUCH_CONTROL_DIR"] = str(tmp_path / f"{prefix.lower()}-control")
    return env


def _run_isolated(
    ledger: Path,
    operation: str,
    repo: Path,
    env: dict[str, str],
    event: dict[str, object],
) -> subprocess.CompletedProcess[str]:
    # Predicate ledgers require an actual owned source, while legacy ledgers
    # may keep a repo-level touch. Supply static evidence for each shell sibling
    # without weakening its missing-path rejection.
    if operation == "record" and "tool_input" not in event:
        posix = ledger.name == "posix_shell_touch_ledger.py"
        source = repo / ("isolation-source.sh" if posix else "isolation-source.bash")
        source.write_text(
            "#!/bin/sh\nset -eu\n" if posix else "#!/bin/bash\nset -euo pipefail\n",
            encoding="utf-8",
        )
        event = {**event, "tool_input": {"file_path": str(source)}}
    return subprocess.run(
        ["python3", str(ledger), operation, str(repo)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env=env,
    )


@pytest.mark.parametrize("sibling", _SIBLING_PARAMS)
def test_this_ledger_and_a_sibling_record_in_different_directories(
    tmp_path: Path, sibling: _SiblingLedger
) -> None:
    """This plugin's ledger and *sibling*'s must never share a state directory.

    Both ledgers run under one shared runtime root here, each recording a
    different session so their marker keys differ. Each must then land its own
    marker in its own directory, and neither marker may appear in the other's
    directory.
    """
    sibling_ledger = _sibling_ledger_path(sibling)
    assert sibling_ledger.is_file(), f"expected sibling ledger at {sibling_ledger}"
    repo = tmp_path / "repo"
    repo.mkdir()
    env = _isolation_env("claude", tmp_path)

    own = _run_isolated(_LEDGER, "record", repo, env, {"session_id": "isolation-own"})
    other = _run_isolated(
        sibling_ledger, "record", repo, env, {"session_id": "isolation-sibling"}
    )

    assert own.returncode == 0, own.stderr
    assert other.returncode == 0, other.stderr
    runtime = tmp_path / "runtime"
    own_dir = runtime / "writing-posix-shell" / "posix-shell-touches"
    other_dir = runtime / sibling.plugin / sibling.touches
    assert own_dir.is_dir()
    assert other_dir.is_dir()
    # Two different directories on disk, not merely two different path
    # strings: `samefile` compares device and inode, so a symlinked or
    # bind-mounted alias between the two is caught as the collision it is.
    assert not own_dir.samefile(other_dir), (
        f"{own_dir} and {other_dir} are one directory"
    )
    # The two sessions differ, so a shared directory would hold both markers
    # and neither set below would have exactly one member.
    own_markers = {path.name for path in own_dir.iterdir()}
    other_markers = {path.name for path in other_dir.iterdir()}
    assert len(own_markers) == 1, own_markers
    assert len(other_markers) == 1, other_markers
    assert own_markers.isdisjoint(other_markers)


@pytest.mark.parametrize("sibling", _SIBLING_PARAMS)
def test_recording_here_leaves_a_sibling_ledger_untouched(
    tmp_path: Path, sibling: _SiblingLedger
) -> None:
    """A touch recorded here must neither create nor satisfy *sibling*'s marker."""
    sibling_ledger = _sibling_ledger_path(sibling)
    repo = tmp_path / "repo"
    repo.mkdir()
    env = _isolation_env("claude", tmp_path)
    event = {"session_id": f"writing-posix-shell-then-{sibling.plugin}"}

    record = _run_isolated(_LEDGER, "record", repo, env, event)
    assert record.returncode == 0, record.stderr
    assert not (tmp_path / "runtime" / sibling.plugin).exists()

    sibling_consume = _run_isolated(sibling_ledger, "consume", repo, env, event)
    assert sibling_consume.returncode != 0

    own_consume = _run_isolated(_LEDGER, "consume", repo, env, event)
    assert own_consume.returncode == 0, own_consume.stderr


@pytest.mark.parametrize("sibling", _SIBLING_PARAMS)
def test_a_sibling_recording_leaves_this_ledger_untouched(
    tmp_path: Path, sibling: _SiblingLedger
) -> None:
    """A touch recorded by *sibling* must neither create nor satisfy this marker."""
    sibling_ledger = _sibling_ledger_path(sibling)
    repo = tmp_path / "repo"
    repo.mkdir()
    env = _isolation_env("claude", tmp_path)
    event = {"session_id": f"{sibling.plugin}-then-writing-posix-shell"}

    record = _run_isolated(sibling_ledger, "record", repo, env, event)
    assert record.returncode == 0, record.stderr
    assert not (tmp_path / "runtime" / "writing-posix-shell").exists()

    own_consume = _run_isolated(_LEDGER, "consume", repo, env, event)
    assert own_consume.returncode != 0

    sibling_consume = _run_isolated(sibling_ledger, "consume", repo, env, event)
    assert sibling_consume.returncode == 0, sibling_consume.stderr


def _touch_event(session: str, path: Path) -> dict[str, object]:
    return {"session_id": session, "tool_input": {"file_path": str(path)}}


@pytest.mark.parametrize("suffix", _SOURCE_SUFFIXES)
def test_consume_prints_the_recorded_touch_path(tmp_path: Path, suffix: str) -> None:
    """The marker carries the edited file, and consume prints it on stdout."""
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    (repo / "pkg").mkdir(parents=True)
    touched = repo / "pkg" / f"edited{suffix}"
    touched.write_text(_OWNED_BODY, encoding="utf-8")
    event = _touch_event("touch-path", touched)

    assert _run("record", repo, state, event=event).returncode == 0
    consumed = _run("consume", repo, state, event=event)

    assert consumed.returncode == 0, consumed.stderr
    assert consumed.stdout.strip() == str(touched.resolve())


def test_consume_prints_the_repo_when_the_event_names_no_file(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    repo.mkdir()
    event = {"session_id": "no-file"}

    recorded = _run("record", repo, state, event=event, names_file=False)
    consumed = _run("consume", repo, state, event=event, names_file=False)

    if _HAS_PREDICATE:
        # A predicate ledger records only a named, owned file.
        assert recorded.returncode != 0
        assert consumed.returncode != 0
        return
    assert recorded.returncode == 0
    assert consumed.returncode == 0, consumed.stderr
    assert consumed.stdout.strip() == str(repo.resolve())


@pytest.mark.parametrize(
    "name",
    [*(f"outside{suffix}" for suffix in _SOURCE_SUFFIXES), "unrelated.txt"],
)
def test_an_ineligible_touch_path_falls_back_to_the_repo(
    tmp_path: Path, name: str
) -> None:
    """A file outside the repo, or of the wrong kind, anchors at the repo root."""
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    repo.mkdir()
    candidate = (tmp_path if name.startswith("outside") else repo) / name
    # A shebang alone would make a shell plugin own the file, whatever its name.
    candidate.write_text(
        "" if name == "unrelated.txt" else _OWNED_BODY, encoding="utf-8"
    )
    event = _touch_event("ineligible", candidate)

    recorded = _run("record", repo, state, event=event)
    consumed = _run("consume", repo, state, event=event)

    if _HAS_PREDICATE:
        # A predicate ledger keeps no record for a file it does not own.
        assert consumed.returncode != 0
        return
    assert recorded.returncode == 0
    assert consumed.returncode == 0, consumed.stderr
    assert consumed.stdout.strip() == str(repo.resolve())


def _only_current(control: Path) -> Path:
    return next(path for path in control.iterdir() if path.suffix == ".current")


def test_a_pre_upgrade_two_field_marker_fails_closed(tmp_path: Path) -> None:
    """A marker written before the touch path was added must not be consumed.

    It also must not raise: the ledger exits non-zero with no traceback, so
    the calling hook takes its `|| exit 0` branch and skips one advisory
    check. The next record rewrites the record in the current format.
    """
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    control = tmp_path / "control"
    repo.mkdir()
    env = {"WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR": str(control)}
    event = {"session_id": "pre-upgrade"}
    assert _run("record", repo, state, event=event, extra_env=env).returncode == 0
    current = _only_current(control)
    # Exactly what the two-field writer emitted: token, then the marker path.
    current.write_bytes(b"\n".join(current.read_bytes().split(b"\n")[:2]))

    consumed = _run("consume", repo, state, event=event, extra_env=env)

    assert consumed.returncode != 0
    assert consumed.stdout == ""
    assert "Traceback" not in consumed.stderr

    assert _run("record", repo, state, event=event, extra_env=env).returncode == 0
    recovered = _run("consume", repo, state, event=event, extra_env=env)
    assert recovered.returncode == 0, recovered.stderr
    assert recovered.stdout.strip() == _expected_touch(repo)


def test_a_pre_upgrade_two_field_marker_ages_out_on_the_ttl(tmp_path: Path) -> None:
    """The unreadable record is not deleted eagerly; the existing TTL reaps it."""
    repo = tmp_path / "repo"
    state = tmp_path / "state"
    control = tmp_path / "control"
    repo.mkdir()
    env = {
        "WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR": str(control),
        "WRITING_POSIX_SHELL_TOUCH_TTL_SECONDS": "60",
    }
    event = {"session_id": "aging"}
    assert _run("record", repo, state, event=event, extra_env=env).returncode == 0
    current = _only_current(control)
    current.write_bytes(b"\n".join(current.read_bytes().split(b"\n")[:2]))

    assert _run("consume", repo, state, event=event, extra_env=env).returncode != 0
    assert current.is_file()

    stale_ns = time.time_ns() - 120 * 1_000_000_000
    os.utime(current, ns=(stale_ns, stale_ns))
    other = {"session_id": "unrelated"}
    assert _run("record", repo, state, event=other, extra_env=env).returncode == 0

    assert not current.exists()
