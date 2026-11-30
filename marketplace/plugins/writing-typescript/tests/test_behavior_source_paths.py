"""Fixture exclusions apply within a fixture, independent of checkout ancestry."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest
from run_behavior_evals import fixture_snapshot, tree_digest

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("ancestor", [".codex", ".codex-home", ".git", "ordinary"])
def test_fixture_ancestor_names_do_not_exclude_source(
    tmp_path: Path, ancestor: str
) -> None:
    (tmp_path / ".nobackup").touch()
    fixture = tmp_path / ancestor / "worktrees/fixture"
    source = fixture / "src/main.ts"
    source.parent.mkdir(parents=True)
    content = "export const value = 1;\n"
    source.write_text(content, encoding="utf-8")
    expected = hashlib.sha256(b"src/main.ts" + content.encode()).hexdigest()
    assert tree_digest(fixture) == expected
    assert fixture_snapshot(fixture) == f"--- src/main.ts ---\n{content}"

    for parent in (fixture, source.parent):
        for name in (".codex", ".codex-home", ".git"):
            excluded = parent / name / "nested/ignored.ts"
            excluded.parent.mkdir(parents=True)
            excluded.write_text("excluded fixture internals\n", encoding="utf-8")
    assert tree_digest(fixture) == expected
    assert fixture_snapshot(fixture) == f"--- src/main.ts ---\n{content}"

    source.write_text(content + "// changed\n", encoding="utf-8")
    assert tree_digest(fixture) != expected
    assert fixture_snapshot(fixture).endswith("// changed\n")
