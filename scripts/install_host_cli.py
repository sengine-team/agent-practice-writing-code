"""Subprocess and JSON listing helpers for host plugin registration."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

from build_marketplace import MARKETPLACE_BASENAME, ROOT, enumerate_plugins
from json_io import is_object_dict, is_object_list

if TYPE_CHECKING:
    from collections.abc import Sequence

MARKETPLACE = "agent-practice-writing-code-local"


@cache
def plugin_names() -> frozenset[str]:
    return frozenset(plugin.name for plugin in enumerate_plugins(ROOT))


def validate_plugins(plugins: Sequence[str]) -> None:
    unknown = set(plugins).difference(plugin_names())
    if unknown:
        rendered = ", ".join(sorted(unknown))
        raise ValueError(f"unknown plugin: {rendered}")


def run_command(command: Sequence[str]) -> str:
    completed = subprocess.run(command, check=False, text=True, capture_output=True)
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    if completed.returncode != 0:
        joined = " ".join(command)
        raise RuntimeError(f"command failed ({completed.returncode}): {joined}")
    return completed.stdout


def run_json(command: Sequence[str]) -> object:
    output = run_command(command)
    try:
        return json.loads(output)
    except json.JSONDecodeError as error:
        joined = " ".join(command)
        raise RuntimeError(f"{joined} returned invalid JSON") from error


def records(value: object, key: str) -> list[object]:
    raw: object = value.get(key, []) if is_object_dict(value) else value
    if not is_object_list(raw):
        raise RuntimeError("marketplace list JSON must contain a list")
    return raw


def marketplace_paths(value: object, *, root_key: str) -> dict[str, str]:
    marketplaces: dict[str, str] = {}
    for record in records(value, "marketplaces"):
        if not is_object_dict(record):
            continue
        name = record.get("name")
        root = record.get(root_key)
        if isinstance(name, str) and isinstance(root, str):
            marketplaces[name] = root
    return marketplaces


def installed_names(value: object) -> set[str]:
    names: set[str] = set()
    for record in records(value, "plugins") + records(value, "installed"):
        if not is_object_dict(record):
            continue
        name = record.get("name")
        if isinstance(name, str):
            names.add(name)
            continue
        plugin_id = record.get("id")
        if isinstance(plugin_id, str):
            names.add(plugin_id.partition("@")[0])
    return names


def _record_selector(record: dict[str, object]) -> str | None:
    for key in ("id", "pluginId", "name"):
        candidate = record.get(key)
        if isinstance(candidate, str):
            return candidate
    return None


def _matching_marketplace_plugin(
    record: object, *, enabled_only: bool, user_scope_only: bool
) -> str | None:
    if not is_object_dict(record):
        return None
    selector = _record_selector(record)
    if selector is None:
        return None
    plugin, separator, marketplace = selector.partition("@")
    resolved_marketplace = marketplace if separator else record.get("marketplaceName")
    if resolved_marketplace != MARKETPLACE or plugin not in plugin_names():
        return None
    if enabled_only and record.get("enabled") is False:
        return None
    scope = record.get("scope")
    if user_scope_only and scope is not None and scope != "user":
        return None
    return plugin


def marketplace_plugins(
    value: object, *, enabled_only: bool, user_scope_only: bool
) -> set[str]:
    items = records(value, "plugins") + records(value, "installed")
    matched = (
        _matching_marketplace_plugin(
            record, enabled_only=enabled_only, user_scope_only=user_scope_only
        )
        for record in items
    )
    return {plugin for plugin in matched if plugin is not None}


def verify_installed(command: Sequence[str], plugins: Sequence[str]) -> None:
    listing = run_json(command)
    installed = (
        marketplace_plugins(listing, enabled_only=True, user_scope_only=True)
        if command[0] in {"claude", "codex"}
        else installed_names(listing)
    )
    missing = set(plugins).difference(installed)
    if missing:
        rendered = ", ".join(sorted(missing))
        raise RuntimeError(f"host did not report installed plugins: {rendered}")


def same_path(left: str, right: Path) -> bool:
    return Path(left).resolve() == right.resolve()


def _preview_marketplace_host(
    host: str, plugin: str, root: Path, *, uninstall: bool
) -> None:
    identifier = f"{plugin}@{MARKETPLACE_BASENAME}-local"
    print(f"Check {host} marketplace registration for {root.parent.parent}")
    if host == "claude":
        action = "uninstall" if uninstall else "install"
        print(shlex.join([host, "plugin", action, identifier]))
        return
    action = "remove" if uninstall else "add"
    print(shlex.join([host, "plugin", action, identifier]))
    print(f"{'Remove' if uninstall else 'Sync'} shipped Codex agents for {plugin}")
    if not uninstall:
        print(f"agent-ops trust-codex-hooks --plugin {identifier} (when available)")


def _preview_grok(plugin: str, root: Path, *, uninstall: bool) -> None:
    if not uninstall:
        print(f"Publish adapted Grok plugin at {root}")
    print(f"Remove existing Grok entries for {plugin} by repo_key")
    if not uninstall:
        print(shlex.join(["grok", "plugin", "install", str(root), "--trust"]))
    print(f"{'Remove' if uninstall else 'Install'} Grok hooks for {plugin}")


def _preview_agy(plugin: str, root: Path, *, uninstall: bool) -> None:
    if uninstall:
        print(shlex.join(["agy", "plugin", "uninstall", plugin]))
        return
    print(shlex.join(["agy", "plugin", "validate", str(root), "--strict"]))
    print(shlex.join(["agy", "plugin", "install", str(root)]))


def preview_host(host: str, plugin: str, stage: Path, *, uninstall: bool) -> None:
    market = host
    root = stage / f"{market}-local" / "plugins" / plugin
    if host in {"claude", "codex"}:
        _preview_marketplace_host(host, plugin, root, uninstall=uninstall)
    elif host == "grok":
        _preview_grok(plugin, root, uninstall=uninstall)
    else:
        _preview_agy(plugin, root, uninstall=uninstall)
