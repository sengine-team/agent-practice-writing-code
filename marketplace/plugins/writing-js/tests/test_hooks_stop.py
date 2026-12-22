"""Stop hook runs the coarse JavaScript gate after an opted-in edit."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import TYPE_CHECKING

from conftest import PLUGIN_DIR, TESTS_DIR, oxlint_bin

if TYPE_CHECKING:
    from pathlib import Path

_POST = PLUGIN_DIR / "hooks" / "common" / "post_edit.sh"
_STOP = PLUGIN_DIR / "hooks" / "common" / "coarse_typecheck.sh"
_CORPUS = TESTS_DIR / "fixtures" / "corpus"


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_DIR)
    env["WRITING_JS_OXLINT"] = oxlint_bin()
    env["WRITING_JS_HOOK_HOST"] = "claude"
    env["WRITING_JS_TOUCH_STATE_DIR"] = env.get(
        "WRITING_JS_TOUCH_STATE_DIR", ""
    ) or str(PLUGIN_DIR / "tests" / ".touch-state")
    return env


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    shutil.copy(_CORPUS / "xss.js", repo / "xss.js")
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "init"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    marker = repo / ".claude" / "writing-js-gate.local"
    marker.parent.mkdir(parents=True)
    marker.write_text("", encoding="utf-8")
    return repo


def test_stop_without_edit_is_silent(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    env = _env()
    env["WRITING_JS_TOUCH_STATE_DIR"] = str(tmp_path / "touches")
    result = subprocess.run(
        ["bash", str(_STOP)],
        input=json.dumps({"session_id": "claude-session"}),
        capture_output=True,
        text=True,
        env=env,
        cwd=repo,
        check=False,
    )
    assert result.returncode == 0
    assert "additionalContext" not in result.stdout


def test_stop_after_edit_reports_gate_failure(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    env = _env()
    env["WRITING_JS_TOUCH_STATE_DIR"] = str(tmp_path / "touches")
    post = subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps(
            {
                "session_id": "claude-session",
                "tool_input": {"file_path": str(repo / "xss.js")},
            }
        ),
        capture_output=True,
        text=True,
        env=env,
        cwd=repo,
        check=False,
    )
    assert post.returncode == 0
    stop = subprocess.run(
        ["bash", str(_STOP)],
        input=json.dumps({"session_id": "claude-session"}),
        capture_output=True,
        text=True,
        env=env,
        cwd=repo,
        check=False,
    )
    assert stop.returncode == 0
    assert "additionalContext" in stop.stdout
    assert "Hooks never satisfy DONE" in stop.stdout
