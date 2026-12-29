"""Install and remove Writing Code plugins, agents and hook trust in Codex."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from build_marketplace import write_agent_hash_manifest
from install_host_cli import run_command, run_json, verify_installed
from install_marketplaces import reconcile_marketplace, remove_marketplace_if_unused
from install_records import MARKETPLACE, marketplace_plugins
from marketplace_layout import ROOT

if TYPE_CHECKING:
    from collections.abc import Sequence


def register_codex(plugins: Sequence[str], stage: Path, *, uninstall: bool) -> None:
    installed = run_json(("codex", "plugin", "list", "--json"))
    if uninstall:
        _uninstall_codex(plugins, stage, installed)
        return
    _install_codex(plugins, stage / "codex-local", installed)


def _uninstall_codex(plugins: Sequence[str], stage: Path, installed: object) -> None:
    managed = marketplace_plugins(installed, enabled_only=False, user_scope_only=True)
    for plugin in plugins:
        if plugin in managed:
            run_command(("codex", "plugin", "remove", f"{plugin}@{MARKETPLACE}"))
        _remove_codex_agents(stage, plugin)
    remove_marketplace_if_unused("codex", root_key="root")


def _install_codex(plugins: Sequence[str], root: Path, installed: object) -> None:
    replaced = reconcile_marketplace("codex", root, root_key="root")
    managed = marketplace_plugins(installed, enabled_only=True, user_scope_only=True)
    requested = set(plugins) | managed if replaced else set(plugins)
    for plugin in sorted(requested):
        run_command(("codex", "plugin", "add", f"{plugin}@{MARKETPLACE}"))
        _sync_codex_agents(root / "plugins" / plugin, uninstall=False)
        _trust_codex_hooks(plugin)
    verify_installed(("codex", "plugin", "list", "--json"), sorted(requested))


def _sync_codex_agents(plugin_root: Path, *, uninstall: bool) -> None:
    installer = plugin_root / "hooks" / "codex" / "install_codex_hooks.sh"
    command = ("bash", str(installer), "--plugin-root", str(plugin_root))
    if uninstall:
        command = (*command, "--uninstall")
    run_command(command)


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
