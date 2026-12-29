"""Shared paths, fixtures, and helpers for the writing-python test suite."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest

if TYPE_CHECKING:
    from collections.abc import Generator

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
    return re.findall(r"```python\n(.*?)```", text, re.DOTALL)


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


# `just test` sets AGENT_PLUGINS_TEST_TOOLS=1 (scripts/test_tools.bash). Under it, a test
# that skips because an external tool is missing must fail, or the suite can pass without
# ever running the gate. A skip counts only when its reason starts with this prefix.
MISSING_TOOL_PREFIX: Final = "missing tool: "
_REQUIRE_TOOLS_ENV: Final = "AGENT_PLUGINS_TEST_TOOLS"


def _skip_reason(report: pytest.TestReport) -> str:
    longrepr = report.longrepr
    if not isinstance(longrepr, tuple):
        return ""
    return str(longrepr[2]).removeprefix("Skipped: ")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Turn a missing-tool skip into a failure when the tools are required."""
    report = yield
    if os.environ.get(_REQUIRE_TOOLS_ENV) != "1" or not report.skipped:
        return report
    reason = _skip_reason(report)
    if reason.startswith(MISSING_TOOL_PREFIX):
        report.outcome = "failed"
        report.longrepr = (
            f"{item.nodeid}: {reason}\n"
            f"{_REQUIRE_TOOLS_ENV}=1 (set by `just test`) forbids skipping a test "
            "for a missing tool. Install it and rerun. mise.toml pins only the "
            "shell tools, Node, pnpm, ruff and Rust (run `just setup`); install any other tool "
            "with its own installer or your system package manager."
        )
    return report
