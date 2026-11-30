"""Port of test-examples.bash — every ```python block in python-typing-advanced.md must pass tools.

ruff and basedpyright are each invoked ONCE over all ex_*.py files (batched glob)
so the slow startup cost is paid once regardless of how many blocks exist.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from conftest import SKILL_DIR, STRICT_CONFIG, python_blocks, run_tool

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(scope="module")
def examples_project(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, int]:
    """Write all python examples to a hermetic project dir; return (dir, block_count)."""
    proj: Path = tmp_path_factory.mktemp("examples")
    config = (
        '[project]\nname = "examples"\nversion = "0"\n'
        'requires-python = ">=3.12"\n\n'
        + STRICT_CONFIG.read_text()
        + '\npythonVersion = "3.12"\n'
    )
    (proj / "pyproject.toml").write_text(config)
    blocks = python_blocks(SKILL_DIR / "python-typing-advanced.md")
    for i, block in enumerate(blocks):
        (proj / f"ex_{i:02d}.py").write_text(block)
    return proj, len(blocks)


def test_examples_extracted(examples_project: tuple[Path, int]) -> None:
    _, count = examples_project
    assert count > 0, "no python examples found in python-typing-advanced.md"


def test_examples_ruff(examples_project: tuple[Path, int]) -> None:
    proj, _ = examples_project
    ex_files = sorted(f.name for f in proj.glob("ex_*.py"))
    result = run_tool("ruff", "check", *ex_files, cwd=proj)
    assert result.returncode == 0, (
        f"a doc example fails ruff:\n{result.stdout}\n{result.stderr}"
    )


def test_examples_basedpyright(examples_project: tuple[Path, int]) -> None:
    proj, _ = examples_project
    ex_files = sorted(f.name for f in proj.glob("ex_*.py"))
    result = run_tool("basedpyright", *ex_files, cwd=proj)
    assert result.returncode == 0, (
        f"a doc example fails basedpyright strict:\n{result.stdout}\n{result.stderr}"
    )
