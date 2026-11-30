"""Port of test-golden.bash — good.py passes both tools; bad.py triggers the four enforced rules.

basedpyright is invoked ONCE on bad.py (module-scoped fixture) so the slow startup
cost is paid once regardless of how many parametrized diagnostic assertions run.
"""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

import pytest
from conftest import STRICT_CONFIG, TESTS_DIR, run_tool

if TYPE_CHECKING:
    import subprocess
    from pathlib import Path


@pytest.fixture(scope="module")
def golden_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Hermetic project with both fixtures; created once per module."""
    proj: Path = tmp_path_factory.mktemp("golden")
    config = (
        '[project]\nname = "golden"\nversion = "0"\n'
        'requires-python = ">=3.12"\n\n'
        + STRICT_CONFIG.read_text()
        + '\npythonVersion = "3.12"\n'
    )
    (proj / "pyproject.toml").write_text(config)
    shutil.copy(TESTS_DIR / "fixtures" / "good.py", proj / "good.py")
    shutil.copy(TESTS_DIR / "fixtures" / "bad.py", proj / "bad.py")
    return proj


@pytest.fixture(scope="module")
def bad_bp_result(golden_project: Path) -> subprocess.CompletedProcess[str]:
    """Run basedpyright on bad.py exactly once; reused by all parametrized assertions."""
    return run_tool("basedpyright", "bad.py", cwd=golden_project)


def test_good_ruff(golden_project: Path) -> None:
    result = run_tool("ruff", "check", "good.py", cwd=golden_project)
    assert result.returncode == 0, (
        f"good.py should pass ruff:\n{result.stdout}\n{result.stderr}"
    )


def test_good_basedpyright(golden_project: Path) -> None:
    result = run_tool("basedpyright", "good.py", cwd=golden_project)
    assert result.returncode == 0, (
        f"good.py should pass basedpyright strict:\n{result.stdout}\n{result.stderr}"
    )


def test_bad_fails_basedpyright(
    bad_bp_result: subprocess.CompletedProcess[str],
) -> None:
    assert bad_bp_result.returncode != 0, "bad.py should FAIL basedpyright strict"


@pytest.mark.parametrize(
    "rule",
    [
        "reportImplicitOverride",
        "reportMissingParameterType",
        "reportMissingTypeArgument",
        "reportUnnecessaryCast",
    ],
)
def test_bad_diagnostic(
    bad_bp_result: subprocess.CompletedProcess[str],
    rule: str,
) -> None:
    combined = bad_bp_result.stdout + bad_bp_result.stderr
    assert rule in combined, f"bad.py missing expected diagnostic: {rule}"
