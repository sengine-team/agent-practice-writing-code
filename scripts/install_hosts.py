"""Register the staged Writing Code plugins with supported agent hosts."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, TypeGuard

if TYPE_CHECKING:
    from collections.abc import Sequence

from build_marketplace import ROOT, enumerate_plugins, write_agent_hash_manifest

type JsonRecord = dict[str, object]

MARKETPLACE = "agent-practice-writing-code-local"


@cache
def _plugin_names() -> frozenset[str]:
    return frozenset(plugin.name for plugin in enumerate_plugins(ROOT))


def register(host: str, plugins: list[str], stage: Path, *, uninstall: bool) -> None:
    """Register or remove the selected plugins for one host."""
    _validate_plugins(plugins)
    match host:
        case "claude":
            _register_claude(plugins, stage, uninstall=uninstall)
        case "codex":
            _register_codex(plugins, stage, uninstall=uninstall)
        case "grok":
            _register_grok(plugins, stage, uninstall=uninstall)
        case "agy":
            _register_agy(plugins, stage, uninstall=uninstall)
        case _:
            raise ValueError(f"unknown host: {host}")


def _validate_plugins(plugins: Sequence[str]) -> None:
    unknown = set(plugins).difference(_plugin_names())
    if unknown:
        rendered = ", ".join(sorted(unknown))
        raise ValueError(f"unknown plugin: {rendered}")


def _run(command: Sequence[str]) -> str:
    completed = subprocess.run(command, check=False, text=True, capture_output=True)
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    if completed.returncode != 0:
        joined = " ".join(command)
        raise RuntimeError(f"command failed ({completed.returncode}): {joined}")
    return completed.stdout


def _grok_uninstall(selector: str, plugin: str) -> None:
    command = ("grok", "plugin", "uninstall", selector, "--confirm", "--keep-data")
    completed = subprocess.run(command, check=False, text=True, capture_output=True)
    if completed.returncode == 0:
        return
    if "not found" not in completed.stderr.lower() or selector == plugin:
        if completed.stderr:
            print(completed.stderr, end="", file=sys.stderr)
        joined = " ".join(command)
        raise RuntimeError(f"command failed ({completed.returncode}): {joined}")
    _run(("grok", "plugin", "uninstall", plugin, "--confirm", "--keep-data"))


def _json(command: Sequence[str]) -> object:
    output = _run(command)
    try:
        return json.loads(output)
    except json.JSONDecodeError as error:
        joined = " ".join(command)
        raise RuntimeError(f"{joined} returned invalid JSON") from error


def _is_json_record(value: object) -> TypeGuard[JsonRecord]:
    return isinstance(value, dict)


def _is_json_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _records(value: object, key: str) -> list[object]:
    records: object = value
    if _is_json_record(value):
        records = value.get(key, [])
    if not _is_json_list(records):
        raise RuntimeError("marketplace list JSON must contain a list")
    return records


def _marketplace_paths(value: object, *, root_key: str) -> dict[str, str]:
    records = _records(value, "marketplaces")
    marketplaces: dict[str, str] = {}
    for record in records:
        if not _is_json_record(record):
            continue
        name = record.get("name")
        root = record.get(root_key)
        if isinstance(name, str) and isinstance(root, str):
            marketplaces[name] = root
    return marketplaces


def _installed_names(value: object) -> set[str]:
    names: set[str] = set()
    for record in _records(value, "plugins") + _records(value, "installed"):
        if not _is_json_record(record):
            continue
        name = record.get("name")
        if isinstance(name, str):
            names.add(name)
            continue
        plugin_id = record.get("id")
        if isinstance(plugin_id, str):
            names.add(plugin_id.partition("@")[0])
    return names


def _verify_installed(command: Sequence[str], plugins: Sequence[str]) -> None:
    listing = _json(command)
    installed = (
        _marketplace_plugins(listing, enabled_only=True, user_scope_only=True)
        if command[0] in {"claude", "codex"}
        else _installed_names(listing)
    )
    missing = set(plugins).difference(installed)
    if missing:
        rendered = ", ".join(sorted(missing))
        raise RuntimeError(f"host did not report installed plugins: {rendered}")


def _marketplace_plugins(
    value: object, *, enabled_only: bool, user_scope_only: bool
) -> set[str]:
    plugins: set[str] = set()
    for record in _records(value, "plugins") + _records(value, "installed"):
        if not _is_json_record(record):
            continue
        name = record.get("name")
        plugin_id = record.get("id")
        codex_plugin_id = record.get("pluginId")
        selector = (
            plugin_id
            if isinstance(plugin_id, str)
            else codex_plugin_id
            if isinstance(codex_plugin_id, str)
            else name
        )
        if not isinstance(selector, str):
            continue
        plugin, separator, marketplace = selector.partition("@")
        if separator and marketplace != MARKETPLACE:
            continue
        record_marketplace = record.get("marketplaceName")
        if not separator and record_marketplace != MARKETPLACE:
            continue
        if plugin not in _plugin_names():
            continue
        enabled = record.get("enabled")
        if enabled_only and enabled is False:
            continue
        scope = record.get("scope")
        if user_scope_only and scope is not None and scope != "user":
            continue
        plugins.add(plugin)
    return plugins


def _same_path(left: str, right: Path) -> bool:
    return Path(left).resolve() == right.resolve()


def _register_claude(plugins: Sequence[str], stage: Path, *, uninstall: bool) -> None:
    installed = _json(("claude", "plugin", "list", "--json"))
    if uninstall:
        for plugin in plugins:
            if plugin in _marketplace_plugins(
                installed, enabled_only=False, user_scope_only=True
            ):
                _run(
                    (
                        "claude",
                        "plugin",
                        "uninstall",
                        f"{plugin}@{MARKETPLACE}",
                        "--keep-data",
                    )
                )
        marketplaces = _marketplace_paths(
            _json(("claude", "plugin", "marketplace", "list", "--json")),
            root_key="path",
        )
        remaining = _marketplace_plugins(
            _json(("claude", "plugin", "list", "--json")),
            enabled_only=False,
            user_scope_only=False,
        )
        if not remaining and MARKETPLACE in marketplaces:
            _run(("claude", "plugin", "marketplace", "remove", MARKETPLACE))
        return

    root = stage / "claude-local"
    marketplaces = _marketplace_paths(
        _json(("claude", "plugin", "marketplace", "list", "--json")), root_key="path"
    )
    existing = marketplaces.get(MARKETPLACE)
    replace_marketplace = existing is not None and not _same_path(existing, root)
    if replace_marketplace:
        _run(("claude", "plugin", "marketplace", "remove", MARKETPLACE))
        existing = None
    if existing is None:
        _run(("claude", "plugin", "marketplace", "add", str(root), "--scope", "user"))
    else:
        _run(("claude", "plugin", "marketplace", "update", MARKETPLACE))
    requested = set(plugins)
    managed = _marketplace_plugins(installed, enabled_only=True, user_scope_only=True)
    if replace_marketplace:
        requested.update(managed)
    for plugin in sorted(requested):
        if not replace_marketplace and plugin in managed:
            _run(
                (
                    "claude",
                    "plugin",
                    "update",
                    f"{plugin}@{MARKETPLACE}",
                    "--scope",
                    "user",
                )
            )
        else:
            _run(
                (
                    "claude",
                    "plugin",
                    "install",
                    f"{plugin}@{MARKETPLACE}",
                    "--scope",
                    "user",
                )
            )
    _verify_installed(("claude", "plugin", "list", "--json"), sorted(requested))


def _register_codex(plugins: Sequence[str], stage: Path, *, uninstall: bool) -> None:
    installed = _json(("codex", "plugin", "list", "--json"))
    if uninstall:
        for plugin in plugins:
            if plugin in _marketplace_plugins(
                installed, enabled_only=False, user_scope_only=True
            ):
                _run(("codex", "plugin", "remove", f"{plugin}@{MARKETPLACE}"))
            _remove_codex_agents(stage, plugin)
        marketplaces = _marketplace_paths(
            _json(("codex", "plugin", "marketplace", "list", "--json")),
            root_key="root",
        )
        remaining = _marketplace_plugins(
            _json(("codex", "plugin", "list", "--json")),
            enabled_only=False,
            user_scope_only=False,
        )
        if not remaining and MARKETPLACE in marketplaces:
            _run(("codex", "plugin", "marketplace", "remove", MARKETPLACE))
        return

    root = stage / "codex-local"
    marketplaces = _marketplace_paths(
        _json(("codex", "plugin", "marketplace", "list", "--json")), root_key="root"
    )
    existing = marketplaces.get(MARKETPLACE)
    replace_marketplace = existing is not None and not _same_path(existing, root)
    if replace_marketplace:
        _run(("codex", "plugin", "marketplace", "remove", MARKETPLACE))
        existing = None
    if existing is None:
        _run(("codex", "plugin", "marketplace", "add", str(root)))
    requested = set(plugins)
    if replace_marketplace:
        requested.update(
            _marketplace_plugins(installed, enabled_only=True, user_scope_only=True)
        )
    for plugin in sorted(requested):
        _run(("codex", "plugin", "add", f"{plugin}@{MARKETPLACE}"))
        _sync_codex_agents(root / "plugins" / plugin, uninstall=False)
        _trust_codex_hooks(plugin)
    _verify_installed(("codex", "plugin", "list", "--json"), sorted(requested))


def _sync_codex_agents(plugin_root: Path, *, uninstall: bool) -> None:
    installer = plugin_root / "hooks" / "codex" / "install_codex_hooks.sh"
    command = ("bash", str(installer), "--plugin-root", str(plugin_root))
    if uninstall:
        command = (*command, "--uninstall")
    _run(command)


def _remove_codex_agents(stage: Path, plugin: str) -> None:
    staged = stage / "codex-local" / "plugins" / plugin
    if staged.is_dir():
        _sync_codex_agents(staged, uninstall=True)
        return
    source = ROOT / "marketplace" / "plugins" / plugin
    with tempfile.TemporaryDirectory() as work:
        payload = Path(work)
        shutil.copytree(source / "agents", payload / "agents")
        write_agent_hash_manifest(source, payload, ROOT)
        (payload / "hooks").symlink_to(source / "hooks", target_is_directory=True)
        _sync_codex_agents(payload, uninstall=True)


def _trust_codex_hooks(plugin: str) -> None:
    if shutil.which("agent-ops") is None:
        print("Skipping Codex hook trust: agent-ops is unavailable", file=sys.stderr)
        return
    command = ("agent-ops", "trust-codex-hooks", "--plugin", f"{plugin}@{MARKETPLACE}")
    completed = subprocess.run(command, check=False, text=True, capture_output=True)
    if completed.returncode == 0:
        return
    if "invalid choice" in completed.stderr or "unknown command" in completed.stderr:
        print("Skipping Codex hook trust: agent-ops is too old", file=sys.stderr)
        return
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    raise RuntimeError(f"command failed ({completed.returncode}): {' '.join(command)}")


def _register_grok(plugins: Sequence[str], stage: Path, *, uninstall: bool) -> None:
    for plugin in plugins:
        _remove_grok_duplicates(plugin)
        if uninstall:
            _remove_grok_hook(plugin)
            continue
        root = stage / "claude-local" / "plugins" / plugin
        _run(("grok", "plugin", "install", str(root), "--trust"))
        _run(
            (
                "bash",
                str(root / "hooks" / "grok" / "install_grok_hooks.sh"),
                "--plugin-root",
                str(root),
            )
        )
    if not uninstall:
        _verify_installed(("grok", "plugin", "list", "--json"), plugins)


def _remove_grok_hook(plugin: str) -> None:
    configured = os.environ.get("GROK_HOME")
    grok_home = Path(configured) if configured else Path.home() / ".grok"
    (grok_home / "hooks" / f"{plugin}-gate.json").unlink(missing_ok=True)


def _remove_grok_duplicates(plugin: str) -> None:
    while True:
        records = _records(_json(("grok", "plugin", "list", "--json")), "plugins")
        keys = _grok_repo_keys(records, plugin)
        if not keys:
            return
        selected = keys[0]
        count_before = len(keys)
        _grok_uninstall(selected, plugin)
        remaining = _grok_repo_keys(
            _records(_json(("grok", "plugin", "list", "--json")), "plugins"), plugin
        )
        if len(remaining) >= count_before:
            raise RuntimeError(f"Grok did not remove an entry for {plugin}")


def _grok_repo_keys(records: Sequence[object], plugin: str) -> list[str]:
    keys: list[str] = []
    for record in records:
        if not _is_json_record(record) or record.get("name") != plugin:
            continue
        key = record.get("repo_key")
        if isinstance(key, str):
            keys.append(key)
        else:
            keys.append(plugin)
    return keys


def _register_agy(plugins: Sequence[str], stage: Path, *, uninstall: bool) -> None:
    installed = _installed_names(_json(("agy", "plugin", "list", "--json")))
    for plugin in plugins:
        if uninstall:
            if plugin in installed:
                _run(("agy", "plugin", "uninstall", plugin))
            continue
        root = stage / "agy-local" / "plugins" / plugin
        _run(("agy", "plugin", "validate", str(root), "--strict"))
        _run(("agy", "plugin", "install", str(root)))
