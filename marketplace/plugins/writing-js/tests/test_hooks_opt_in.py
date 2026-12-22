"""Opt-in marker contract for writing-js hooks."""

from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING

from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

_OPT = PLUGIN_DIR / "hooks" / "common" / "opt_in.sh"


def _run_opt(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(_OPT), str(repo)],
        capture_output=True,
        text=True,
        env=os.environ.copy(),
        check=False,
    )


def test_opt_in_missing_is_disabled(tmp_path: Path) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    result = _run_opt(tmp_path)
    assert result.returncode == 0
    assert "disabled" in result.stdout


def test_opt_in_local_marker_enabled(tmp_path: Path) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    marker = tmp_path / ".claude" / "writing-js-gate.local"
    marker.parent.mkdir(parents=True)
    marker.write_text("", encoding="utf-8")
    result = _run_opt(tmp_path)
    assert result.returncode == 0
    assert "enabled" in result.stdout
