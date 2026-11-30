"""Both host formats carry the same bounded, evidence-based agent contract."""

from __future__ import annotations

import json
import tomllib

from conftest import PLUGIN_DIR


def test_agent_formats_share_the_complete_contract() -> None:
    for role in ("implementer", "reviewer"):
        stem = PLUGIN_DIR / "agents" / f"posix-shell-{role}"
        markdown = stem.with_suffix(".md").read_text()
        config = tomllib.loads(stem.with_suffix(".toml").read_text())
        assert config["name"] == f"posix-shell-{role}"
        assert config["model"] == "gpt-5.6-terra"
        assert config["model_reasoning_effort"] == "high"
        prompt = config["developer_instructions"]
        assert isinstance(prompt, str)
        assert markdown.split("---", 2)[2].strip() == prompt.strip()
        for term in (
            "writing-posix-shell",
            "2017",
            "2024",
            "#!/bin/sh",
            "set -eu",
            "caller options",
            "dash",
            "BusyBox ash",
            "supplementary",
            "--run",
            "--full",
            "DONE",
            "behavioral tests",
            "Hooks",
            "incomplete",
            "review-policy.json",
            "authorization",
            "project gate",
        ):
            assert term in prompt, (role, term)
        if role == "reviewer":
            assert config["sandbox_mode"] == "read-only"
            assert "No actionable findings." in prompt
            assert "Do not edit" in prompt
        else:
            assert "missing tools" in prompt


def test_review_contract_stays_within_the_packaged_policy() -> None:
    policy = json.loads((PLUGIN_DIR / "review-policy.json").read_text())
    prompt = (PLUGIN_DIR / "agents/posix-shell-reviewer.md").read_text()
    for lens in policy["lenses"]["required"]:
        assert lens in prompt
    assert policy["reviewer_count"]["default"] == 1
    assert policy["reviewer_count"]["max"] == 2
    assert "One reviewer by default" in prompt
    assert "at most two unasked" in prompt
