"""Both host formats retain the same Bash agent contract."""

from __future__ import annotations

import tomllib

from conftest import PLUGIN_DIR


def test_agent_formats_and_required_evidence() -> None:
    for role in ("implementer", "reviewer"):
        stem = PLUGIN_DIR / "agents" / f"bash-{role}"
        markdown = stem.with_suffix(".md").read_text()
        config = tomllib.loads(stem.with_suffix(".toml").read_text())
        assert config["name"] == f"bash-{role}"
        assert config["model"] == "gpt-5.6-terra"
        assert config["model_reasoning_effort"] == "high"
        prompt = config["developer_instructions"]
        assert isinstance(prompt, str)
        for text in (markdown, prompt):
            for term in (
                "writing-bash",
                "set -euo pipefail",
                "caller options",
                "--run",
                "DONE",
                "behavioral tests",
                "Hooks",
                "review-policy.json",
                "authorization",
            ):
                assert term in text, (role, term)
        if role == "reviewer":
            assert config["sandbox_mode"] == "read-only"
            assert "No actionable findings." in prompt
            assert "Do not edit" in prompt
        else:
            assert "missing" in prompt
            assert "--full" in prompt
