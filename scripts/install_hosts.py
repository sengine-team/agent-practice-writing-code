"""Register the staged Writing Code plugins with supported agent hosts."""

from __future__ import annotations

from typing import TYPE_CHECKING

from host_install.codex import register_codex
from host_install.grok import register_grok
from host_install.host_cli import run_command, run_json, verify_installed
from host_install.marketplaces import (
    reconcile_marketplace,
    remove_marketplace_if_unused,
)
from host_install.records import (
    MARKETPLACE,
    installed_names,
    marketplace_plugins,
    plugin_names,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


def register(host: str, plugins: list[str], stage: Path, *, uninstall: bool) -> None:
    """Register or remove the selected plugins for one host."""
    _validate_plugins(plugins)
    match host:
        case "claude":
            _register_claude(plugins, stage, uninstall=uninstall)
        case "codex":
            register_codex(plugins, stage, uninstall=uninstall)
        case "grok":
            register_grok(plugins, stage, uninstall=uninstall)
        case "agy":
            _register_agy(plugins, stage, uninstall=uninstall)
        case _:
            raise ValueError(f"unknown host: {host}")


def _validate_plugins(plugins: Sequence[str]) -> None:
    unknown = set(plugins).difference(plugin_names())
    if unknown:
        rendered = ", ".join(sorted(unknown))
        raise ValueError(f"unknown plugin: {rendered}")


def _register_claude(plugins: Sequence[str], stage: Path, *, uninstall: bool) -> None:
    installed = run_json(("claude", "plugin", "list", "--json"))
    if uninstall:
        _uninstall_claude(plugins, installed)
        return
    _install_claude(plugins, stage / "claude-local", installed)


def _uninstall_claude(plugins: Sequence[str], installed: object) -> None:
    managed = marketplace_plugins(installed, enabled_only=False, user_scope_only=True)
    for plugin in plugins:
        if plugin in managed:
            run_command(
                (
                    "claude",
                    "plugin",
                    "uninstall",
                    f"{plugin}@{MARKETPLACE}",
                    "--keep-data",
                )
            )
    remove_marketplace_if_unused("claude", root_key="path")


def _install_claude(plugins: Sequence[str], root: Path, installed: object) -> None:
    replaced = reconcile_marketplace(
        "claude",
        root,
        root_key="path",
        add_extra=("--scope", "user"),
        update_existing=True,
    )
    managed = marketplace_plugins(installed, enabled_only=True, user_scope_only=True)
    requested = set(plugins) | managed if replaced else set(plugins)
    for plugin in sorted(requested):
        verb = "update" if (not replaced and plugin in managed) else "install"
        run_command(
            ("claude", "plugin", verb, f"{plugin}@{MARKETPLACE}", "--scope", "user")
        )
    verify_installed(("claude", "plugin", "list", "--json"), sorted(requested))


def _register_agy(plugins: Sequence[str], stage: Path, *, uninstall: bool) -> None:
    installed = installed_names(run_json(("agy", "plugin", "list", "--json")))
    if uninstall:
        for plugin in plugins:
            if plugin in installed:
                run_command(("agy", "plugin", "uninstall", plugin))
        return
    for plugin in plugins:
        root = stage / "agy-local" / "plugins" / plugin
        run_command(("agy", "plugin", "validate", str(root), "--strict"))
        run_command(("agy", "plugin", "install", str(root)))
