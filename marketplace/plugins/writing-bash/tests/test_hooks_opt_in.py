"""Local marker authorization is checked on both hook events."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from bash_hook_support import event, fake_gate, invoke, setup_repo

if TYPE_CHECKING:
    from pathlib import Path


def test_disabled_then_enabled_same_session_does_not_replay(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    marker = repo / ".claude/writing-bash-gate.local"
    marker.unlink()
    path = repo / "script"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    log = fake_gate(tmp_path, env)
    assert invoke(repo, env, "post_edit.sh", event(path)).stdout == ""
    marker.touch()
    assert invoke(repo, env, "coarse_check.sh", {"session_id": "session"}).stdout == ""
    assert not log.exists()


def test_tracked_marker_is_refused(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    subprocess.run(
        ["git", "add", ".claude/writing-bash-gate.local"], cwd=repo, check=True
    )
    path = repo / "script.bash"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    log = fake_gate(tmp_path, env)
    assert invoke(repo, env, "post_edit.sh", event(path)).stdout == ""
    assert not log.exists()


def test_marker_removed_during_edit_clears_matching_prior_touch(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / "script"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    fake_gate(tmp_path, env)
    invoke(repo, env, "post_edit.sh", event(path))
    marker = repo / ".claude/writing-bash-gate.local"
    marker.unlink()
    invoke(repo, env, "post_edit.sh", event(path))
    marker.touch()
    assert invoke(repo, env, "coarse_check.sh", {"session_id": "session"}).stdout == ""
