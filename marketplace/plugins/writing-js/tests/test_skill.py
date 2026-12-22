"""Validate writing-js SKILL.md routing, frontmatter, and gate contract."""

from __future__ import annotations

import re

from conftest import SKILL_DIR

_SKILL_TEXT = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")


def test_skill_frontmatter_opens() -> None:
    assert _SKILL_TEXT.splitlines()[0] == "---"


def test_skill_frontmatter_name() -> None:
    assert re.search(r"^name: writing-js$", _SKILL_TEXT, re.MULTILINE)


def test_skill_routes_vanilla_javascript() -> None:
    lowered = _SKILL_TEXT.lower()
    assert "vanilla" in lowered or "javascript" in lowered
    assert ".js" in _SKILL_TEXT
    assert "writing-typescript" in _SKILL_TEXT


def test_skill_names_the_gate() -> None:
    assert "oxlint" in _SKILL_TEXT
    assert "node --check" in _SKILL_TEXT
    assert "resolve_gate.sh" in _SKILL_TEXT
    assert "DONE" in _SKILL_TEXT


def test_skill_keeps_typescript_files_out() -> None:
    assert ".ts" in _SKILL_TEXT
    assert "Do not use" in _SKILL_TEXT or "do not use" in _SKILL_TEXT.lower()
