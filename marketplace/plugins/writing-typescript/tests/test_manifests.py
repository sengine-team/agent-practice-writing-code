from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[4]
PLUGIN_ROOT = ROOT / "marketplace/plugins/writing-typescript"


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_host_manifests_expose_the_plugin_surface() -> None:
    claude = _read_json(PLUGIN_ROOT / ".claude-plugin/plugin.json")
    codex = _read_json(PLUGIN_ROOT / ".codex-plugin/plugin.json")

    for manifest in (claude, codex):
        assert manifest["name"] == "writing-typescript"
        assert manifest["version"] == "0.1.0"
        assert manifest["skills"] == "./skills/"

    assert "hooks" not in claude
    assert codex["hooks"] == "./hooks/codex/hooks.json"
    assert (PLUGIN_ROOT / "hooks/codex/hooks.json").is_file()


def test_component_registry_runs_the_plugin_suite() -> None:
    components = tomllib.loads((ROOT / "components.toml").read_text(encoding="utf-8"))
    entry = next(
        plugin
        for plugin in components["plugin"]
        if plugin["name"] == "writing-typescript"
    )

    assert entry == {
        "name": "writing-typescript",
        "test": [
            "bash",
            "marketplace/plugins/writing-typescript/tests/run.bash",
        ],
    }


def test_review_policy_requires_typescript_review_lenses() -> None:
    policy = _read_json(PLUGIN_ROOT / "review-policy.json")

    assert policy["consumer"] == "writing-typescript"
    required = policy["lenses"]["required"]
    assert required == ["correctness", "typing", "behavior", "tests"]
    assert all("security" not in lens.lower() for lens in required)
