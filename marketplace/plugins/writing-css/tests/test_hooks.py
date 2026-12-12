"""Post-edit hook stays advisory, opt-in, and under the 50ms budget."""

from __future__ import annotations

import json
import os
import subprocess
import time
from typing import TYPE_CHECKING

from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

HOOK = PLUGIN_DIR / "hooks/common/post_edit.sh"


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    return repo


def _event(path: Path) -> str:
    return json.dumps(
        {
            "session_id": "css-hook",
            "tool_name": "Write",
            "tool_input": {"file_path": str(path)},
        }
    )


def test_hook_is_silent_without_opt_in(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    css = repo / "app.css"
    css.write_text(".x { color: red !important; }\n", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(HOOK)],
        input=_event(css),
        text=True,
        capture_output=True,
        check=False,
        cwd=repo,
    )
    assert result.returncode == 0
    assert result.stdout == ""


def test_hook_reports_important_when_opted_in(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / ".claude").mkdir()
    (repo / ".claude/writing-css-gate.local").touch()
    css = repo / "app.css"
    css.write_text(".x { color: red !important; }\n", encoding="utf-8")
    env = os.environ.copy()
    env["PATH"] = "/usr/bin:/bin"
    result = subprocess.run(
        ["bash", str(HOOK)],
        input=_event(css),
        text=True,
        capture_output=True,
        check=False,
        cwd=repo,
        env=env,
    )
    assert result.returncode == 0
    assert "important" in result.stdout
    assert "hookSpecificOutput" in result.stdout


def test_fallback_hook_finishes_under_50ms(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / ".claude").mkdir()
    (repo / ".claude/writing-css-gate.local").touch()
    css = repo / "app.css"
    css.write_text(".x { color: var(--ink); }\n", encoding="utf-8")
    env = os.environ.copy()
    env["PATH"] = "/usr/bin:/bin"
    started = time.perf_counter()
    result = subprocess.run(
        ["bash", str(HOOK)],
        input=_event(css),
        text=True,
        capture_output=True,
        check=False,
        cwd=repo,
        env=env,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000
    assert result.returncode == 0
    assert elapsed_ms < 50


def test_hook_reports_one_line_duplicate(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / ".claude").mkdir()
    (repo / ".claude/writing-css-gate.local").touch()
    css = repo / "app.css"
    css.write_text(".card { margin: 1em; color: navy; margin: 0; }\n", encoding="utf-8")
    env = os.environ.copy()
    env["PATH"] = "/usr/bin:/bin"
    result = subprocess.run(
        ["bash", str(HOOK)],
        input=_event(css),
        text=True,
        capture_output=True,
        check=False,
        cwd=repo,
        env=env,
    )
    assert result.returncode == 0
    assert "duplicate" in result.stdout


def test_hook_accepts_multiline_var(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / ".claude").mkdir()
    (repo / ".claude/writing-css-gate.local").touch()
    css = repo / "app.css"
    css.write_text(".x { color: var(\n  --ink\n); }\n", encoding="utf-8")
    env = os.environ.copy()
    env["PATH"] = "/usr/bin:/bin"
    result = subprocess.run(
        ["bash", str(HOOK)],
        input=_event(css),
        text=True,
        capture_output=True,
        check=False,
        cwd=repo,
        env=env,
    )
    assert result.returncode == 0
    assert result.stdout == ""


def test_codex_stop_emits_system_message(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / ".claude").mkdir()
    (repo / ".claude/writing-css-gate.local").touch()
    css = repo / "app.css"
    css.write_text(".x { color: red !important; }\n", encoding="utf-8")
    post = PLUGIN_DIR / "hooks/common/codex_post_edit.sh"
    stop = PLUGIN_DIR / "hooks/common/codex_coarse_check.sh"
    subprocess.run(
        ["bash", str(post)],
        input=_event(css),
        text=True,
        capture_output=True,
        check=False,
        cwd=repo,
    )
    result = subprocess.run(
        ["bash", str(stop)],
        input='{"session_id":"css-hook"}',
        text=True,
        capture_output=True,
        check=False,
        cwd=repo,
    )
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert "systemMessage" in payload
    assert "important" in payload["systemMessage"]
