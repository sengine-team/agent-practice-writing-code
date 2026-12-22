# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/hook_debug_tests.py.tmpl
# Regenerate with: just hooks
"""Tests for the WRITING_POSIX_SHELL_HOOK_DEBUG switch on the writing-posix-shell hook bodies.

With the switch off a hook stays silent on stderr. With WRITING_POSIX_SHELL_HOOK_DEBUG=1 it writes one
"writing-posix-shell hook: ..." line per decision and still exits 0 with the same stdout.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent.parent
_COMMON = PLUGIN_DIR / "hooks" / "common"
_POST = _COMMON / "post_edit.sh"
_COARSE = _COMMON / "coarse_check.sh"
_CODEX = _COMMON / "codex_post_edit.sh"
_GROK = _COMMON / "grok_post_edit.sh"
_PREFIX = "writing-posix-shell hook: "
_MARKER = ".claude/writing-posix-shell-gate.local"
_SWITCH = "WRITING_POSIX_SHELL_HOOK_DEBUG"


def _run(
    script: Path,
    event: object,
    cwd: Path,
    state: Path,
    debug: str | None,
) -> subprocess.CompletedProcess[str]:
    return _run_text(script, json.dumps(event), cwd, state, debug)


def _run_text(
    script: Path,
    text: str,
    cwd: Path,
    state: Path,
    debug: str | None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop(_SWITCH, None)
    env["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_DIR)
    # hooks.json sets the host for the Claude Code route; the adapters set their own.
    env["WRITING_POSIX_SHELL_HOOK_HOST"] = "claude"
    env["WRITING_POSIX_SHELL_TOUCH_STATE_DIR"] = str(state / "state")
    env["WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR"] = str(state / "control")
    if debug is not None:
        env[_SWITCH] = debug
    return subprocess.run(
        ["bash", str(script)],
        input=text,
        capture_output=True,
        text=True,
        env=env,
        cwd=cwd,
        check=False,
    )


def _repo(tmp_path: Path) -> tuple[Path, Path]:
    """A git repository holding one source file and no opt-in marker."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    source = repo / "sample.sh"
    source.write_text("\n", encoding="utf-8")
    return repo, source


def _outside(tmp_path: Path) -> tuple[Path, Path]:
    """A source file outside any git repository, and a different working directory."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    source = elsewhere / "sample.sh"
    source.write_text("\n", encoding="utf-8")
    return work, source


def _reason_lines(stderr: str) -> list[str]:
    lines = stderr.splitlines()
    assert all(line.startswith(_PREFIX) for line in lines), stderr
    return [line.removeprefix(_PREFIX) for line in lines]


def _event(source: Path) -> dict[str, object]:
    return {"session_id": "s", "tool_input": {"file_path": str(source)}}


def test_debug_off_is_silent_when_not_opted_in(tmp_path: Path) -> None:
    repo, source = _repo(tmp_path)
    result = _run(_POST, _event(source), repo, tmp_path, None)
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_debug_value_other_than_one_stays_silent(tmp_path: Path) -> None:
    repo, source = _repo(tmp_path)
    result = _run(_POST, _event(source), repo, tmp_path, "0")
    assert result.returncode == 0
    assert result.stderr == ""


def test_debug_on_explains_the_opt_in_skip(tmp_path: Path) -> None:
    repo, source = _repo(tmp_path)
    quiet = _run(_POST, _event(source), repo, tmp_path, None)
    loud = _run(_POST, _event(source), repo, tmp_path, "1")
    assert loud.returncode == 0
    assert loud.stdout == quiet.stdout
    reasons = _reason_lines(loud.stderr)
    assert len(reasons) == 1
    assert reasons[0].startswith(f"skip: not opted in (marker {_MARKER} missing")


def test_debug_off_is_silent_outside_the_project(tmp_path: Path) -> None:
    work, source = _outside(tmp_path)
    result = _run(_POST, _event(source), work, tmp_path, None)
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_debug_on_explains_the_outside_project_skip(tmp_path: Path) -> None:
    work, source = _outside(tmp_path)
    loud = _run(_POST, _event(source), work, tmp_path, "1")
    assert loud.returncode == 0
    assert loud.stdout == ""
    reasons = _reason_lines(loud.stderr)
    assert len(reasons) == 1
    assert reasons[0].startswith("skip: path outside project")


def test_debug_on_explains_a_missing_file_path(tmp_path: Path) -> None:
    repo, _source = _repo(tmp_path)
    loud = _run(_POST, {"tool_input": {}}, repo, tmp_path, "1")
    assert loud.returncode == 0
    assert loud.stdout == ""
    assert _reason_lines(loud.stderr) == ["skip: no file_path in hook input"]


def test_end_of_turn_debug_off_is_silent(tmp_path: Path) -> None:
    repo, _source = _repo(tmp_path)
    result = _run(_COARSE, {"session_id": "s"}, repo, tmp_path, None)
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_end_of_turn_debug_on_explains_the_missing_edit_record(
    tmp_path: Path,
) -> None:
    repo, _source = _repo(tmp_path)
    loud = _run(_COARSE, {"session_id": "s"}, repo, tmp_path, "1")
    assert loud.returncode == 0
    assert loud.stdout == ""
    assert _reason_lines(loud.stderr) == [
        "skip: no edit record to consume for this session"
    ]


def _codex_event(source: Path) -> dict[str, object]:
    patch = f"*** Begin Patch\n*** Update File: {source}\n@@\n-x\n+y\n*** End Patch\n"
    return {"session_id": "s", "tool_name": "apply_patch", "tool_input": {"patch": patch}}


def test_codex_adapter_debug_off_is_silent(tmp_path: Path) -> None:
    repo, source = _repo(tmp_path)
    result = _run(_CODEX, _codex_event(source), repo, tmp_path, None)
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_codex_adapter_debug_on_explains_the_opt_in_skip(tmp_path: Path) -> None:
    repo, source = _repo(tmp_path)
    loud = _run(_CODEX, _codex_event(source), repo, tmp_path, "1")
    assert loud.returncode == 0
    assert loud.stdout == ""
    reasons = _reason_lines(loud.stderr)
    # The body gives the reason, then the adapter notes that no advisory came back.
    assert len(reasons) == 2
    assert reasons[0].startswith(f"skip: not opted in (marker {_MARKER} missing")
    assert reasons[1] == "skip: post-edit body produced no advisory"


def test_grok_adapter_debug_off_is_silent(tmp_path: Path) -> None:
    repo, source = _repo(tmp_path)
    result = _run(_GROK, _event(source), repo, tmp_path, None)
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_grok_adapter_debug_on_explains_the_opt_in_skip(tmp_path: Path) -> None:
    repo, source = _repo(tmp_path)
    loud = _run(_GROK, _event(source), repo, tmp_path, "1")
    assert loud.returncode == 0
    assert loud.stdout == ""
    reasons = _reason_lines(loud.stderr)
    assert len(reasons) == 1
    assert reasons[0].startswith(f"skip: not opted in (marker {_MARKER} missing")
