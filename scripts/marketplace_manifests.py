"""Write the Claude and Codex plugin manifests and marketplace listings."""

from __future__ import annotations

from typing import TYPE_CHECKING

from json_io import JsonObject, JsonValue, read_json_object, write_json
from marketplace_layout import MARKETPLACE_AUTHOR

if TYPE_CHECKING:
    from pathlib import Path


def stage_claude_plugin(plugin_dir: Path, plugin_root: Path, version: str) -> None:
    manifest = read_json_object(plugin_dir / ".claude-plugin" / "plugin.json")
    manifest["version"] = version
    manifest.setdefault("author", {"name": MARKETPLACE_AUTHOR})
    write_json(plugin_root / ".claude-plugin" / "plugin.json", manifest)


def stage_codex_plugin(plugin_dir: Path, plugin_root: Path, version: str) -> None:
    manifest = read_json_object(plugin_dir / ".codex-plugin" / "plugin.json")
    manifest["version"] = version
    manifest.pop(
        "agents", None
    )  # Codex schema rejects it; agents go to ~/.codex/agents/ at install
    write_json(plugin_root / ".codex-plugin" / "plugin.json", manifest)


def write_marketplace(target: Path, host: str, name: str, plugins: list[Path]) -> None:
    """Write the listing for a host that installs from one; Antigravity has none."""
    if host == "claude":
        claude: list[JsonValue] = [_claude_entry(root.name, root) for root in plugins]
        write_json(
            target / ".claude-plugin" / "marketplace.json",
            _claude_marketplace(name, claude),
        )
    elif host == "codex":
        codex: list[JsonValue] = [_codex_entry(root.name) for root in plugins]
        write_json(
            target / ".agents" / "plugins" / "marketplace.json",
            _codex_marketplace(name, codex),
        )


def _claude_entry(name: str, plugin_dir: Path) -> JsonObject:
    src = read_json_object(plugin_dir / ".claude-plugin" / "plugin.json")
    return {
        "name": name,
        "source": f"./plugins/{name}",
        "description": src.get("description", ""),
        "author": {"name": MARKETPLACE_AUTHOR},
    }


def _codex_entry(name: str) -> JsonObject:
    return {
        "name": name,
        "source": {"source": "local", "path": f"./plugins/{name}"},
        "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
        "category": "Developer Tools",
    }


def _claude_marketplace(name: str, entries: list[JsonValue]) -> JsonObject:
    return {
        "$schema": "https://anthropic.com/claude-code/marketplace.schema.json",
        "name": name,
        "description": "Shared cross-agent developer-tools marketplace.",
        "owner": {"name": MARKETPLACE_AUTHOR},
        "plugins": entries,
    }


def _codex_marketplace(name: str, entries: list[JsonValue]) -> JsonObject:
    label = "Local" if name.endswith("-local") else "Repo Pinned"
    return {
        "name": name,
        "interface": {"displayName": f"Agent Practice Writing Code {label}"},
        "plugins": entries,
    }
