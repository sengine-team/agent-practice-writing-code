"""Print what an install or removal would do on each host."""

from __future__ import annotations

import shlex
from typing import TYPE_CHECKING

from marketplace_build.layout import MARKETPLACE_BASENAME

if TYPE_CHECKING:
    from pathlib import Path


def preview_host(host: str, plugin: str, stage: Path, *, uninstall: bool) -> None:
    market = host
    root = stage / f"{market}-local" / "plugins" / plugin
    if host in {"claude", "codex"}:
        _preview_marketplace_host(host, plugin, root, uninstall=uninstall)
    elif host == "grok":
        _preview_grok(plugin, root, uninstall=uninstall)
    else:
        _preview_agy(plugin, root, uninstall=uninstall)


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
