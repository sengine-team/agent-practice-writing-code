from __future__ import annotations

import tomllib

import pytest
from conftest import PLUGIN_DIR

NAMES = ("ts-implementer", "ts-reviewer")


@pytest.mark.parametrize("name", NAMES)
def test_agent_definitions_are_pinned_and_defer_to_skill(name: str) -> None:
    markdown = (PLUGIN_DIR / "agents" / f"{name}.md").read_text(encoding="utf-8")
    with (PLUGIN_DIR / "agents" / f"{name}.toml").open("rb") as stream:
        codex = tomllib.load(stream)
    assert markdown.startswith("---\n")
    assert f"name: {name}" in markdown
    assert "model: sonnet" in markdown
    assert "writing-typescript" in markdown
    assert codex["name"] == name
    assert codex["model"] == "gpt-5.6-terra"
    assert codex["model_reasoning_effort"] == "high"
    assert "writing-typescript" in codex["developer_instructions"]


def test_reviewer_is_read_only_and_uses_punchlist_contract() -> None:
    markdown = (PLUGIN_DIR / "agents/ts-reviewer.md").read_text(encoding="utf-8")
    with (PLUGIN_DIR / "agents/ts-reviewer.toml").open("rb") as stream:
        codex = tomllib.load(stream)
    assert "Edit" not in markdown.partition("---\n")[2].partition("---")[0]
    assert codex["sandbox_mode"] == "read-only"
    for phrase in (
        "changed paths",
        "relevant tests and references",
        "deterministic gate results",
        "selected lenses",
        "No actionable findings.",
        "Do not edit",
    ):
        assert phrase in markdown


def test_agents_preserve_gate_and_typescript_safety_rules() -> None:
    sources = tuple(
        (PLUGIN_DIR / "agents" / name).read_text(encoding="utf-8")
        for name in (
            "ts-implementer.md",
            "ts-implementer.toml",
            "ts-reviewer.md",
            "ts-reviewer.toml",
        )
    )
    for phrase in (
        "unknown",
        "any",
        "assertion",
        "@ts-ignore",
        "@ts-expect-error",
        "lint",
        "type-check",
        "scoped",
        "Hooks are advisory only",
    ):
        assert all(phrase in source for source in sources)
