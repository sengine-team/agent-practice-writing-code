"""Skill and agent files carry the CSS gate contract."""

from __future__ import annotations

import json
import tomllib

from conftest import PLUGIN_DIR


def test_skill_names_the_css_gate() -> None:
    text = (PLUGIN_DIR / "skills/writing-css/SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: writing-css\n")
    assert "Use when" in text.split("---", 2)[1]
    for term in ("stylelint", "biome", "EPUB", "print", "DONE", "resolve_gate.sh"):
        assert term in text


def test_agent_formats_repeat_the_gate() -> None:
    for role in ("implementer", "reviewer"):
        stem = PLUGIN_DIR / "agents" / f"css-{role}"
        markdown = stem.with_suffix(".md").read_text(encoding="utf-8")
        config = tomllib.loads(stem.with_suffix(".toml").read_text(encoding="utf-8"))
        assert config["name"] == f"css-{role}"
        prompt = config["developer_instructions"]
        assert isinstance(prompt, str)
        for text in (markdown, prompt):
            for term in ("writing-css", "stylelint", "biome", "DONE", "Hooks"):
                assert term in text
        if role == "reviewer":
            assert config["sandbox_mode"] == "read-only"
            assert "No actionable findings." in prompt


def test_manifests_and_review_policy() -> None:
    claude = json.loads(
        (PLUGIN_DIR / ".claude-plugin/plugin.json").read_text(encoding="utf-8")
    )
    policy = json.loads((PLUGIN_DIR / "review-policy.json").read_text(encoding="utf-8"))
    assert claude["name"] == "writing-css"
    assert claude["skills"] == "./skills/"
    assert policy["consumer"] == "writing-css"
    assert policy["reviewer_count"]["default"] == 1
