"""Isolated event fixtures; these do not prove native host firing."""

from __future__ import annotations

import json
import os
import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

from conftest import PLUGIN_DIR


def setup_repo(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    marker = repo / ".claude/writing-posix-shell-gate.local"
    marker.parent.mkdir()
    marker.touch()
    env = dict(os.environ)
    env.update(
        WRITING_POSIX_SHELL_HOOK_HOST="claude",
        WRITING_POSIX_SHELL_TOUCH_STATE_DIR=str(tmp_path / "state"),
        WRITING_POSIX_SHELL_TOUCH_CONTROL_DIR=str(tmp_path / "control"),
        CLAUDE_PLUGIN_ROOT=str(PLUGIN_DIR),
    )
    return repo, env


def invoke(
    repo: Path, env: dict[str, str], script: str, event: object
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(PLUGIN_DIR / "hooks/common" / script)],
        cwd=repo,
        env=env,
        input=json.dumps(event),
        text=True,
        capture_output=True,
        check=False,
    )


def event(path: Path, session: str = "session") -> dict[str, object]:
    return {"session_id": session, "tool_input": {"file_path": str(path)}}


def fake_gate(tmp_path: Path, env: dict[str, str]) -> Path:
    log = tmp_path / "gate-log"
    gate = tmp_path / "safe-gate"
    gate.write_text(
        '#!/usr/bin/env bash\nset -euo pipefail\nprintf "%s\\0" "$@" >>"$POSIX_HOOK_LOG"\necho "static finding"\nexit 1\n'
    )
    gate.chmod(0o755)
    env.update(WRITING_POSIX_SHELL_GATE_RESOLVER=str(gate), POSIX_HOOK_LOG=str(log))
    return log
