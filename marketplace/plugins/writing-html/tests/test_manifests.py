"""Host and packaging contracts for writing-html."""

from __future__ import annotations

import json

from conftest import PLUGIN_DIR


def test_host_manifests_declare_the_html_skill() -> None:
    for host in ("claude", "codex"):
        manifest = json.loads(
            (PLUGIN_DIR / f".{host}-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        assert manifest["name"] == "writing-html"
        assert manifest["skills"] == "./skills/"
        if host == "codex":
            assert manifest["hooks"] == "./hooks/codex/hooks.json"
            assert manifest["interface"]["displayName"] == "Writing HTML"


def test_review_policy_and_payload() -> None:
    policy = json.loads((PLUGIN_DIR / "review-policy.json").read_text(encoding="utf-8"))
    payload = json.loads(
        (PLUGIN_DIR / "installed-payload.json").read_text(encoding="utf-8")
    )
    assert policy["consumer"] == "writing-html"
    assert policy["reviewer_count"]["default"] == 1
    assert payload["installedPayloadFor"] == ["repo-setup"]
