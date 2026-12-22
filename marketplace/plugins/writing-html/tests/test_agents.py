"""Both host formats retain the same HTML agent contract."""

from __future__ import annotations

import tomllib

from conftest import PLUGIN_DIR


def test_agent_formats_and_required_evidence() -> None:
    for role in ("implementer", "reviewer"):
        stem = PLUGIN_DIR / "agents" / f"html-{role}"
        markdown = stem.with_suffix(".md").read_text(encoding="utf-8")
        config = tomllib.loads(stem.with_suffix(".toml").read_text(encoding="utf-8"))
        assert config["name"] == f"html-{role}"
        prompt = config["developer_instructions"]
        assert isinstance(prompt, str)
        for text in (markdown, prompt):
            for term in (
                "writing-html",
                "XHTML",
                "web-html5",
                "epub-xhtml5-se",
                "static-docs",
                "resolve_gate.sh",
                "DONE",
                "Hooks",
                "review-policy.json",
                "authorization",
            ):
                assert term in text, (role, term)
        if role == "reviewer":
            assert config["sandbox_mode"] == "read-only"
            assert "No actionable findings." in prompt
            assert "Do not edit" in prompt
