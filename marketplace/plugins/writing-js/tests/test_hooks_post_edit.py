"""Advisory PostToolUse hook for vanilla JavaScript and HTML games."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import TYPE_CHECKING

from conftest import OXLINT_CONFIG, PLUGIN_DIR, TESTS_DIR, oxlint_bin

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    import pytest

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


def test_post_edit_starts_oxlint_once_and_no_heavy_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Count the programs the hook starts: elapsed time depends on the machine's load."""
    target = _repo(tmp_path, opt_in=True) / "good.js"
    real = {name: shutil.which(name) for name in ("python3", "git", "node", "npm")}
    log, bin_dir = tmp_path / "log", tmp_path / "bin"
    bin_dir.mkdir()
    # oxlint is a Node program itself, so it runs with the PATH from before.
    oxlint = f'env PATH="{os.environ["PATH"]}" "{oxlint_bin()}"'
    for name, program in (real | {"oxlint": oxlint, "tsc": "false"}).items():
        note = f'echo {name} $(echo "$@") >>"{log}"'
        wrapper = f'#!/bin/sh\nset -f\n{note}\nexec {program} "$@"\n'
        (bin_dir / name).write_text(wrapper, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("WRITING_JS_OXLINT", str(bin_dir / "oxlint"))
    event = {"session_id": "s", "tool_input": {"file_path": str(target)}}
    assert _post_edit(event, cwd=target.parent).returncode == 0
    started = log.read_text(encoding="utf-8").splitlines()
    lint = f"oxlint -c {OXLINT_CONFIG} -f json -- {target}"
    assert [line for line in started if line.startswith("oxlint -c")] == [lint]
    names = sorted(line.split()[0] for line in started if " --version" not in line)
    assert names == ["git"] * 2 + ["oxlint"] + ["python3"] * 3, started
