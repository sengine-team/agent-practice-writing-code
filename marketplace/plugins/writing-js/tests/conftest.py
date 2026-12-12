"""Shared paths and helpers for the writing-js test suite."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Final, TypeGuard

import pytest

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping

TESTS_DIR = Path(__file__).resolve().parent
PLUGIN_DIR = TESTS_DIR.parent
SKILL_DIR = PLUGIN_DIR / "skills" / "writing-js"
GATE = SKILL_DIR / "resolve_gate.sh"
OXLINT_CONFIG = SKILL_DIR / "oxlintrc.json"

MISSING_TOOL_PREFIX: Final = "missing tool: "
_REQUIRE_TOOLS_ENV: Final = "AGENT_PLUGINS_TEST_TOOLS"


def is_object_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def is_object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def object_dict(value: object) -> dict[str, object]:
    assert is_object_dict(value)
    return value


def load_json(path: Path) -> dict[str, object]:
    data: object = json.loads(path.read_text(encoding="utf-8"))
    return object_dict(data)


def oxlint_bin() -> str:
    override = os.environ.get("WRITING_JS_OXLINT")
    candidates: list[str] = []
    if override:
        candidates.append(override)
    found = shutil.which("oxlint")
    if found and "/mise/shims/" not in found:
        candidates.append(found)
    mise_root = Path.home() / ".local/share/mise/installs/npm-oxlint"
    if mise_root.is_dir():
        candidates.extend(
            str(install / "node_modules" / ".bin" / "oxlint")
            for install in sorted(mise_root.iterdir(), reverse=True)
        )
    for candidate in candidates:
        path = Path(candidate)
        if not path.is_file():
            continue
        probe = subprocess.run(
            [str(path), "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        if probe.returncode == 0:
            return str(path)
    pytest.skip(f"{MISSING_TOOL_PREFIX}oxlint")
    raise AssertionError("unreachable")


def run_gate(
    *args: str,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    merged["WRITING_JS_OXLINT"] = oxlint_bin()
    if env:
        merged.update(env)
    return subprocess.run(
        ["bash", str(GATE), *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        env=merged,
        check=False,
    )


def _skip_reason(report: pytest.TestReport) -> str:
    longrepr = report.longrepr
    if not isinstance(longrepr, tuple):
        return ""
    return str(longrepr[2]).removeprefix("Skipped: ")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if os.environ.get(_REQUIRE_TOOLS_ENV) != "1" or not report.skipped:
        return report
    reason = _skip_reason(report)
    if reason.startswith(MISSING_TOOL_PREFIX):
        report.outcome = "failed"
        report.longrepr = (
            f"{item.nodeid}: {reason}\n"
            f"{_REQUIRE_TOOLS_ENV}=1 forbids skipping a test for a missing tool."
        )
    return report
