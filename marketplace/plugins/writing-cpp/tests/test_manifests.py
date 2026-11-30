"""Validate both plugin.json manifests, review-policy.json and the payload contract."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path
    from typing import TypeGuard

type JsonValue = (
    str | int | float | bool | dict[str, "JsonValue"] | list["JsonValue"] | None
)
type JsonObject = dict[str, JsonValue]


def _is_json_object(value: object) -> TypeGuard[JsonObject]:
    return isinstance(value, dict)


def _read_json(path: Path) -> JsonObject:
    data: object = json.loads(path.read_text(encoding="utf-8"))
    if not _is_json_object(data):
        raise TypeError(f"{path} must contain a JSON object")
    return data


@pytest.mark.parametrize("host", ["claude", "codex"])
def test_manifest(host: str) -> None:
    path = PLUGIN_DIR / f".{host}-plugin" / "plugin.json"
    assert path.exists(), f"missing {path}"
    data = _read_json(path)
    assert data.get("name") == "writing-cpp", "name must be writing-cpp"
    assert data.get("version") == "0.1.0"
    assert data.get("skills") == "./skills/", "skills must be ./skills/"
    assert "mcpServers" not in data, "skills-only plugin must NOT declare mcpServers"
    if host == "codex":
        assert data.get("hooks") == "./hooks/codex/hooks.json"
        iface = data.get("interface")
        assert _is_json_object(iface), "codex interface must be an object"
        assert iface.get("category") == "Developer Tools"
        assert iface.get("displayName") == "Writing C++"
        assert iface.get("brandColor") == "#00599C"


def test_manifest_versions_and_descriptions_are_aligned() -> None:
    manifests = [
        _read_json(PLUGIN_DIR / f".{host}-plugin" / "plugin.json")
        for host in ("claude", "codex")
    ]
    versions: set[str] = set()
    descriptions: set[str] = set()
    for item in manifests:
        version = item["version"]
        assert isinstance(version, str)
        versions.add(version)
        description = item["description"]
        assert isinstance(description, str)
        descriptions.add(description)
    assert len(versions) == 1, "both manifests must carry the same version"
    assert len(descriptions) == 1, "both manifests must carry the same description"


def test_review_policy_shape() -> None:
    data = _read_json(PLUGIN_DIR / "review-policy.json")
    assert data.get("consumer") == "writing-cpp"
    reviewer_count = data.get("reviewer_count")
    assert _is_json_object(reviewer_count)
    assert reviewer_count.get("default") == 1
    assert reviewer_count.get("max") == 2
    assert data.get("no_findings") == "No actionable findings."


def test_declares_installed_payload_for_repo_setup_binding() -> None:
    """Host plugin.json files reject unknown keys, so the dependency lives here."""
    contract = _read_json(PLUGIN_DIR / "installed-payload.json")
    consumers = contract.get("installedPayloadFor")
    assert isinstance(consumers, list)
    assert "repo-setup" in consumers
