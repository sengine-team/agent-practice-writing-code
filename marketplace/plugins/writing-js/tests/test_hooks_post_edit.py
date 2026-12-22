"""Advisory PostToolUse hook for vanilla JavaScript and HTML games."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from typing import TYPE_CHECKING

from conftest import OXLINT_CONFIG, PLUGIN_DIR, TESTS_DIR, oxlint_bin

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_POST = PLUGIN_DIR / "hooks" / "common" / "post_edit.sh"
_CORPUS = TESTS_DIR / "fixtures" / "corpus"
_HTML = TESTS_DIR / "fixtures" / "html"


def _post_edit(
    stdin_obj: Mapping[str, object],
    *,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_DIR)
    env["WRITING_JS_OXLINT"] = oxlint_bin()
    env["WRITING_JS_HOOK_HOST"] = "claude"
    return subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps(stdin_obj),
        capture_output=True,
        text=True,
        env=env,
        cwd=cwd,
        check=False,
    )


def _repo(tmp_path: Path, *, opt_in: bool) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    shutil.copy(_CORPUS / "good.js", repo / "good.js")
    shutil.copy(_CORPUS / "xss.js", repo / "xss.js")
    shutil.copy(_HTML / "game.html", repo / "game.html")
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "init"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    if opt_in:
        marker = repo / ".claude" / "writing-js-gate.local"
        marker.parent.mkdir(parents=True)
        marker.write_text("", encoding="utf-8")
    return repo


def test_no_opt_in_is_silent(tmp_path: Path) -> None:
    repo = _repo(tmp_path, opt_in=False)
    result = _post_edit({"tool_input": {"file_path": str(repo / "xss.js")}}, cwd=repo)
    assert result.returncode == 0
    assert "additionalContext" not in result.stdout


def test_xss_edit_emits_advisory(tmp_path: Path) -> None:
    repo = _repo(tmp_path, opt_in=True)
    result = _post_edit(
        {
            "session_id": "claude-session",
            "tool_input": {"file_path": str(repo / "xss.js")},
        },
        cwd=repo,
    )
    assert result.returncode == 0
    assert "additionalContext" in result.stdout
    assert "innerHTML" in result.stdout or "no-restricted-properties" in result.stdout
    assert "Hooks never satisfy DONE" in result.stdout


def test_html_game_edit_emits_advisory(tmp_path: Path) -> None:
    repo = _repo(tmp_path, opt_in=True)
    result = _post_edit(
        {
            "session_id": "claude-session",
            "tool_input": {"file_path": str(repo / "game.html")},
        },
        cwd=repo,
    )
    assert result.returncode == 0
    assert "additionalContext" in result.stdout


def test_clean_edit_stays_silent(tmp_path: Path) -> None:
    repo = _repo(tmp_path, opt_in=True)
    result = _post_edit(
        {
            "session_id": "claude-session",
            "tool_input": {"file_path": str(repo / "good.js")},
        },
        cwd=repo,
    )
    assert result.returncode == 0
    assert "additionalContext" not in result.stdout


def test_post_edit_stays_close_to_warmed_oxlint(tmp_path: Path) -> None:
    repo = _repo(tmp_path, opt_in=True)
    target = repo / "good.js"
    event = {
        "session_id": "claude-session",
        "tool_input": {"file_path": str(target)},
    }
    oxlint = oxlint_bin()
    subprocess.run(
        [oxlint, "-c", str(OXLINT_CONFIG), "-f", "json", "--", str(target)],
        capture_output=True,
        check=False,
    )
    _post_edit(event, cwd=repo)
    oxlint_started = time.perf_counter()
    subprocess.run(
        [oxlint, "-c", str(OXLINT_CONFIG), "-f", "json", "--", str(target)],
        capture_output=True,
        check=False,
    )
    oxlint_ms = (time.perf_counter() - oxlint_started) * 1000
    started = time.perf_counter()
    result = _post_edit(event, cwd=repo)
    elapsed_ms = (time.perf_counter() - started) * 1000
    assert result.returncode == 0
    assert elapsed_ms < oxlint_ms + 400, (
        f"post_edit took {elapsed_ms:.1f}ms; oxlint took {oxlint_ms:.1f}ms"
    )
