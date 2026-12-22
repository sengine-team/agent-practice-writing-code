"""Pytest setup for the standalone POSIX shell plugin tests."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest

if TYPE_CHECKING:
    from collections.abc import Generator

PLUGIN_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN_DIR / "skills" / "writing-posix-shell"))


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
