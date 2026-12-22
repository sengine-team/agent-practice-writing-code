"""Validate Claude and Codex plugin manifests and hook registration."""

from __future__ import annotations

import pytest
from conftest import PLUGIN_DIR, load_json, object_dict


@pytest.mark.parametrize("host", ["claude", "codex"])
def test_manifest(host: str) -> None:
    data = load_json(PLUGIN_DIR / f".{host}-plugin" / "plugin.json")
    assert data.get("name") == "writing-js"
    assert data.get("skills") == "./skills/"
    assert "mcpServers" not in data
    if host == "codex":
        iface = object_dict(data.get("interface", {}))
        assert iface.get("category") == "Developer Tools"
        assert iface.get("displayName")


def test_manifest_versions_align() -> None:
    versions: list[object] = []
    descriptions: list[object] = []
    for host in ("claude", "codex"):
        data = load_json(PLUGIN_DIR / f".{host}-plugin" / "plugin.json")
        versions.append(data["version"])
        descriptions.append(data["description"])
    assert len(set(versions)) == 1
    assert len(set(descriptions)) == 1


def test_codex_manifest_selects_codex_hooks() -> None:
    manifest = load_json(PLUGIN_DIR / ".codex-plugin" / "plugin.json")
    assert manifest["hooks"] == "./hooks/codex/hooks.json"


def test_claude_hooks_register_post_edit_and_stop() -> None:
    data = load_json(PLUGIN_DIR / "hooks" / "hooks.json")
    text = str(data)
    assert "post_edit.sh" in text
    assert "coarse_typecheck.sh" in text
    hooks = data["hooks"]
    assert isinstance(hooks, dict)
    assert "PostToolUse" in hooks
    assert "Stop" in hooks
