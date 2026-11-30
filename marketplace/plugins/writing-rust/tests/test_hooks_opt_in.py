"""opt_in.sh: disabled by default, enabled by an untracked marker, refused if tracked."""

from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING

from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

_OPT = PLUGIN_DIR / "hooks" / "common" / "opt_in.sh"


def _run_opt(
    repo: Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    e = os.environ.copy()
    if env:
        e.update(env)
    return subprocess.run(
        ["bash", str(_OPT), str(repo)],
        capture_output=True,
        text=True,
        env=e,
    )


def test_opt_in_missing_is_disabled(tmp_path: Path) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    r = _run_opt(tmp_path)
    assert r.returncode == 0
    assert "disabled" in r.stdout


def test_opt_in_local_marker_enabled(tmp_path: Path) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    marker = tmp_path / ".claude" / "writing-rust-gate.local"
    marker.parent.mkdir(parents=True)
    marker.write_text("")
    r = _run_opt(tmp_path)
    assert r.returncode == 0
    assert "enabled" in r.stdout


def test_opt_in_tracked_marker_refused(tmp_path: Path) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    marker = tmp_path / ".claude" / "writing-rust-gate.local"
    marker.parent.mkdir(parents=True)
    marker.write_text("")
    subprocess.run(["git", "add", "-f", str(marker)], cwd=tmp_path, check=True)
    # Staging alone is enough for ls-files; commit matches real "tracked file" cases.
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "m"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    r = _run_opt(tmp_path)
    assert r.returncode == 2
    assert "tracked" in r.stderr.lower() or "refuse" in r.stderr.lower()
