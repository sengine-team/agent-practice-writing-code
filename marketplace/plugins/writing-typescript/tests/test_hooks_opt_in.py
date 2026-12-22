from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

SCRIPT = PLUGIN_DIR / "hooks/common/opt_in.sh"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def test_marker_is_opt_in_and_tracked_marker_is_refused(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    disabled = subprocess.run(
        ["bash", str(SCRIPT), str(repo)], capture_output=True, text=True
    )
    assert disabled.returncode == 0
    assert disabled.stdout.strip() == "disabled"

    marker = repo / ".claude/writing-typescript-gate.local"
    marker.parent.mkdir()
    marker.touch()
    enabled = subprocess.run(
        ["bash", str(SCRIPT), str(repo)], capture_output=True, text=True
    )
    assert enabled.returncode == 0
    assert enabled.stdout.strip() == "enabled"

    _git(repo, "add", str(marker.relative_to(repo)))
    tracked = subprocess.run(
        ["bash", str(SCRIPT), str(repo)], capture_output=True, text=True
    )
    assert tracked.returncode == 2
    assert "refusing tracked opt-in marker" in tracked.stderr
