"""Toolchain tests skip, with a reason, when a tool cannot run ``--version``."""

from __future__ import annotations

import stat
from typing import TYPE_CHECKING

from conftest import MISSING_TOOL_PREFIX, requires_tools

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_failing_shim_skips_with_a_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shim = tmp_path / "clang-format"
    _ = shim.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", str(tmp_path))

    mark = requires_tools("clang-format")

    assert mark.args == (True,)
    reason = str(mark.kwargs["reason"])
    assert reason.startswith(MISSING_TOOL_PREFIX)
    assert "`clang-format --version` exited 1" in reason


def test_empty_path_skips_with_a_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")

    mark = requires_tools("clang-tidy", "cmake")

    assert mark.args == (True,)
    reason = str(mark.kwargs["reason"])
    assert "`clang-tidy --version` could not start" in reason
    assert "`cmake --version` could not start" in reason
