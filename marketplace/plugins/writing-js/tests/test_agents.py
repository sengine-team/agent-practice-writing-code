"""Validate js-implementer and js-reviewer agent definitions."""

from __future__ import annotations

import tomllib

import pytest
from conftest import PLUGIN_DIR

AGENTS_DIR = PLUGIN_DIR / "agents"
_AGENT_NAMES = ("js-implementer", "js-reviewer")
CODEX_MODEL = "gpt-5.6-terra"


def _frontmatter(name: str) -> tuple[str, dict[str, str]]:
    path = AGENTS_DIR / f"{name}.md"
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    assert lines[0] == "---"
    close_idx = next(
        (i for i, ln in enumerate(lines[1:], start=1) if ln.strip() == "---"),
        None,
    )
    assert close_idx is not None
    fields: dict[str, str] = {}
    for line in lines[1:close_idx]:
        if ":" in line:
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
    return text, fields


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_markdown_exists(name: str) -> None:
    assert (AGENTS_DIR / f"{name}.md").is_file()


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_frontmatter(name: str) -> None:
    text, fields = _frontmatter(name)
    assert fields.get("name") == name
    assert "writing-js" in text
    assert "oxlint" in text


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_agent_toml(name: str) -> None:
    path = AGENTS_DIR / f"{name}.toml"
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    assert data["name"] == name
    assert data["model"] == CODEX_MODEL
    assert data["model_reasoning_effort"] == "high"
    instructions = data["developer_instructions"]
    assert isinstance(instructions, str)
    assert "writing-js" in instructions
