"""Validate both plugin.json manifests, review-policy.json, and components.toml."""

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

_REPO_ROOT = PLUGIN_DIR.parents[2]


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
    assert data.get("name") == "writing-rust", "name must be writing-rust"
    assert data.get("skills") == "./skills/", "skills must be ./skills/"
    assert "mcpServers" not in data, "skills-only plugin must NOT declare mcpServers"
    if host == "codex":
        iface = data.get("interface")
        assert _is_json_object(iface), "codex interface must be an object"
        assert iface.get("category") == "Developer Tools", (
            "codex interface.category must be Developer Tools"
        )
        assert iface.get("displayName"), "codex interface.displayName required"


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
    assert data.get("consumer") == "writing-rust"
    reviewer_count = data.get("reviewer_count")
    assert _is_json_object(reviewer_count)
    assert reviewer_count.get("default") == 1
    assert reviewer_count.get("max") == 2


def test_declares_installed_payload_for_repo_setup_binding() -> None:
    """writing-rust follows writing-python as an installed language payload.

    Host plugin.json files reject unknown keys under strict validation, so the
    dependency is declared in the plugin-root installed-payload contract.
    """
    contract = _read_json(PLUGIN_DIR / "installed-payload.json")
    consumers = contract.get("installedPayloadFor")
    assert isinstance(consumers, list)
    assert "repo-setup" in consumers


def test_components_toml_registers_writing_rust_with_an_existing_test_path() -> None:
    registry_text = (_REPO_ROOT / "components.toml").read_text(encoding="utf-8")
    assert 'name = "writing-rust"' in registry_text
    runner = "marketplace/plugins/writing-rust/tests/run.bash"
    assert runner in registry_text
    assert (_REPO_ROOT / runner).is_file(), f"test path {runner} must exist"
