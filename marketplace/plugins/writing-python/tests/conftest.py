"""Shared paths, fixtures, and helpers for the writing-python test suite."""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
PLUGIN_DIR = TESTS_DIR.parent
SKILL_DIR = PLUGIN_DIR / "skills" / "writing-python"
STRICT_CONFIG = SKILL_DIR / "strict-config.toml"


def load_json(path: Path) -> dict[str, object]:
    """Load a JSON object from *path*."""
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def run_tool(tool: str, *args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run ``uvx <tool> [args]`` and return the completed process."""
    return subprocess.run(
        ["uvx", tool, *args],
        capture_output=True,
        text=True,
        cwd=cwd,
    )


def load_toml(path: Path) -> dict:  # type: ignore[type-arg]
    """Load a TOML file and return the parsed dict."""
    with path.open("rb") as fh:
        return tomllib.load(fh)


def python_blocks(md_path: Path) -> list[str]:
    """Return all ```python ... ``` code blocks from a Markdown file."""
    text = md_path.read_text()
    return re.findall(r"```python\n(.*?)```", text, re.S)


@pytest.fixture
def strict_project(tmp_path: Path) -> Path:
    """Create a hermetic project dir with the shipped strict-config + a Python pin."""
    config = (
        '[project]\nname = "strictproject"\nversion = "0"\n'
        'requires-python = ">=3.12"\n\n'
        + STRICT_CONFIG.read_text()
        + '\npythonVersion = "3.12"\n'
    )
    (tmp_path / "pyproject.toml").write_text(config)
    return tmp_path
