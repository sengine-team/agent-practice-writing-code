"""Shared repo and subprocess helpers for Python coarse-typecheck hook tests."""

from __future__ import annotations

import json
import os
import subprocess
from typing import TYPE_CHECKING

from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

_COARSE = PLUGIN_DIR / "hooks" / "common" / "coarse_typecheck.sh"
_CODEX = PLUGIN_DIR / "hooks" / "common" / "codex_coarse_typecheck.sh"
_GROK = PLUGIN_DIR / "hooks" / "common" / "grok_coarse_typecheck.sh"
_LEDGER = PLUGIN_DIR / "hooks" / "common" / "python_touch_ledger.py"
_POST = PLUGIN_DIR / "hooks" / "common" / "post_edit.sh"
_CODEX_POST = PLUGIN_DIR / "hooks" / "common" / "codex_post_edit.sh"
_GROK_POST = PLUGIN_DIR / "hooks" / "common" / "grok_post_edit.sh"


def _run_coarse(
    repo: Path,
    *,
    env: dict[str, str] | None = None,
    script: Path = _COARSE,
    event: dict[str, str] | None = None,
    record_touch: bool = True,
) -> subprocess.CompletedProcess[str]:
    e = os.environ.copy()
    e["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_DIR)
    host = "codex" if script == _CODEX else "grok" if script == _GROK else "claude"
    e["WRITING_PYTHON_HOOK_HOST"] = host
    e["WRITING_PYTHON_TOUCH_STATE_DIR"] = str(repo.parent / "touch-state")
    if env:
        e.update(env)
    hook_event = (
        event
        if event is not None
        else (
            {"sessionId": "test-session"}
            if host == "grok"
            else {"session_id": "test-session"}
        )
    )
    if record_touch and script in {_COARSE, _CODEX, _GROK}:
        subprocess.run(
            ["python3", str(_LEDGER), "record", str(repo)],
            input=json.dumps(hook_event),
            text=True,
            env=e,
            check=True,
        )
    return subprocess.run(
        ["bash", str(script)],
        input=json.dumps(hook_event),
        capture_output=True,
        text=True,
        env=e,
        cwd=repo,
    )



def _init_git(repo: Path) -> None:
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "i"],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _opt_in(repo: Path) -> None:
    marker = repo / ".claude" / "writing-python-gate.local"
    marker.parent.mkdir(parents=True)
    marker.write_text("")


def _makefile_repo(tmp_path: Path, *, typecheck_body: str) -> Path:
    """Repo with lint/typecheck/test so resolve_gate picks makefile branch."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "Makefile").write_text(
        f"lint:\n\t@true\ntypecheck:\n\t{typecheck_body}\ntest:\n\t@true\n",
        encoding="utf-8",
    )
    _init_git(repo)
    return repo

