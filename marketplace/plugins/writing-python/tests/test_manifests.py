"""Port of test-manifests.bash — validate both plugin.json manifests."""

from __future__ import annotations

import json

import pytest
from conftest import PLUGIN_DIR


@pytest.mark.parametrize("host", ["claude", "codex"])
def test_manifest(host: str) -> None:
    path = PLUGIN_DIR / f".{host}-plugin" / "plugin.json"
    assert path.exists(), f"missing {path}"
    data = json.loads(path.read_text())
    assert data.get("name") == "writing-python", "name must be writing-python"
    assert data.get("skills") == "./skills/", "skills must be ./skills/"
    assert "mcpServers" not in data, "skills-only plugin must NOT declare mcpServers"
    if host == "codex":
        iface = data.get("interface", {})
        assert iface.get("category") == "Developer Tools", (
            "codex interface.category must be Developer Tools"
        )
        assert iface.get("displayName"), "codex interface.displayName required"


def test_manifest_versions_and_descriptions_are_aligned() -> None:
    manifests = []
    for host in ("claude", "codex"):
        path = PLUGIN_DIR / f".{host}-plugin" / "plugin.json"
        manifests.append(json.loads(path.read_text(encoding="utf-8")))
    assert {item["version"] for item in manifests} == {"0.3.0"}
    assert len({item["description"] for item in manifests}) == 1
    assert "lightweight review" in manifests[0]["description"].lower()


def test_codex_manifest_selects_codex_hooks() -> None:
    manifest = json.loads(
        (PLUGIN_DIR / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8")
    )
    assert manifest["hooks"] == "./hooks/codex/hooks.json"


def test_codex_hooks_use_one_host_adapter_per_event() -> None:
    data = json.loads(
        (PLUGIN_DIR / "hooks" / "codex" / "hooks.json").read_text(encoding="utf-8")
    )
    assert set(data["hooks"]) == {"PostToolUse", "Stop"}
    post = data["hooks"]["PostToolUse"]
    stop = data["hooks"]["Stop"]
    assert len(post) == len(stop) == 1
    assert post[0]["matcher"] == "apply_patch|Edit|Write"
    assert "matcher" not in stop[0]
    assert len(post[0]["hooks"]) == len(stop[0]["hooks"]) == 1
    assert "codex_post_edit.sh" in post[0]["hooks"][0]["command"]
    assert "codex_coarse_typecheck.sh" in stop[0]["hooks"][0]["command"]


def test_codex_interface_describes_skill_and_hook_checks() -> None:
    manifest = json.loads(
        (PLUGIN_DIR / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8")
    )
    interface_text = " ".join(
        str(value)
        for key, value in manifest["interface"].items()
        if key in {"shortDescription", "longDescription", "defaultPrompt"}
    )
    assert "skills-only" not in interface_text.lower()
    assert "skill" in interface_text.lower()
    assert "hook" in interface_text.lower()


def test_codex_default_prompt_keeps_ui_advisories_out_of_done() -> None:
    manifest = json.loads(
        (PLUGIN_DIR / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8")
    )
    prompt = " ".join(manifest["interface"]["defaultPrompt"])
    assert "UI-only hook advisories" in prompt
    assert "rely on the project gate" in prompt
    assert "use advisory hook checks" not in prompt


def test_declares_installed_payload_for_repo_setup_binding() -> None:
    """writing-python is the installed language payload repo-setup binds against.

    Host plugin.json files reject unknown keys under strict validation, so the
    dependency is declared in the plugin-root installed-payload contract.
    """
    contract = json.loads(
        (PLUGIN_DIR / "installed-payload.json").read_text(encoding="utf-8")
    )
    consumers = contract.get("installedPayloadFor")
    assert isinstance(consumers, list)
    assert "repo-setup" in consumers
