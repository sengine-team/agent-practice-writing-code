from __future__ import annotations

import subprocess
from pathlib import Path

from conftest import PLUGIN_DIR

_HAS = PLUGIN_DIR / "hooks" / "common" / "has_ruff_config.sh"


def _has(file_path: Path) -> int:
    return subprocess.run(
        ["bash", str(_HAS), str(file_path)],
        capture_output=True,
        text=True,
    ).returncode


def test_detects_pyproject_ruff_in_parent(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.ruff]\n")
    nested = tmp_path / "pkg" / "mod.py"
    nested.parent.mkdir()
    nested.write_text("x = 1\n")
    assert _has(nested) == 0


def test_no_ruff_config(tmp_path: Path) -> None:
    f = tmp_path / "a.py"
    f.write_text("x = 1\n")
    assert _has(f) == 1


def test_ruff_toml_beside_file(tmp_path: Path) -> None:
    (tmp_path / "ruff.toml").write_text("line-length = 100\n")
    f = tmp_path / "a.py"
    f.write_text("x = 1\n")
    assert _has(f) == 0
