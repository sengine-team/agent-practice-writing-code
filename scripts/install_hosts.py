"""Register the staged Writing Code plugins with supported agent hosts."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from build_marketplace import ROOT, content_token, write_agent_hash_manifest
from install_host_cli import (
    MARKETPLACE,
    installed_names,
    marketplace_paths,
    marketplace_plugins,
    records,
    run_command,
    run_json,
    same_path,
    validate_plugins,
    verify_installed,
)
from json_io import is_object_dict

if TYPE_CHECKING:
    from collections.abc import Sequence


def register(host: str, plugins: list[str], stage: Path, *, uninstall: bool) -> None:
    """Register or remove the selected plugins for one host."""
    validate_plugins(plugins)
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


def _remove_marketplace_if_unused(host: str, *, root_key: str) -> None:
    marketplaces = marketplace_paths(
        run_json((host, "plugin", "marketplace", "list", "--json")), root_key=root_key
    )
    remaining = marketplace_plugins(
        run_json((host, "plugin", "list", "--json")),
        enabled_only=False,
        user_scope_only=False,
    )
    if not remaining and MARKETPLACE in marketplaces:
        run_command((host, "plugin", "marketplace", "remove", MARKETPLACE))


def _reconcile_marketplace(
    host: str,
    root: Path,
    *,
    root_key: str,
    add_extra: Sequence[str] = (),
    update_existing: bool = False,
) -> bool:
    marketplaces = marketplace_paths(
        run_json((host, "plugin", "marketplace", "list", "--json")), root_key=root_key
    )
    existing = marketplaces.get(MARKETPLACE)
    replaced = existing is not None and not same_path(existing, root)
    if replaced:
        run_command((host, "plugin", "marketplace", "remove", MARKETPLACE))
        existing = None
    if existing is None:
        run_command((host, "plugin", "marketplace", "add", str(root), *add_extra))
    elif update_existing:
        run_command((host, "plugin", "marketplace", "update", MARKETPLACE))
    return replaced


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
    _remove_marketplace_if_unused("claude", root_key="path")


def _install_claude(plugins: Sequence[str], root: Path, installed: object) -> None:
    replaced = _reconcile_marketplace(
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


def _register_codex(plugins: Sequence[str], stage: Path, *, uninstall: bool) -> None:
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
    _remove_marketplace_if_unused("codex", root_key="root")


def _install_codex(plugins: Sequence[str], root: Path, installed: object) -> None:
    replaced = _reconcile_marketplace("codex", root, root_key="root")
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


def _grok_uninstall(selector: str, plugin: str) -> None:
    command = ("grok", "plugin", "uninstall", selector, "--confirm", "--keep-data")
    completed = subprocess.run(command, check=False, text=True, capture_output=True)
    if completed.returncode == 0:
        return
    if "not found" not in completed.stderr.lower() or selector == plugin:
        if completed.stderr:
            print(completed.stderr, end="", file=sys.stderr)
        raise RuntimeError(
            f"command failed ({completed.returncode}): {' '.join(command)}"
        )
    run_command(("grok", "plugin", "uninstall", plugin, "--confirm", "--keep-data"))


def _is_nongrok_model_line(line: str) -> bool:
    if not line.startswith("model:"):
        return False
    value = line.removeprefix("model:").strip().strip("\"'")
    return not (value.startswith("grok-") and value != "grok-4.6")


def _omit_nongrok_model_lines(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    if not source.startswith("---\n"):
        return
    front, closing, body = source[4:].partition("---\n")
    if not closing:
        return
    kept = [line for line in front.splitlines() if not _is_nongrok_model_line(line)]
    path.write_text(
        "---\n" + "\n".join(kept) + "\n---\n" + body,
        encoding="utf-8",
        newline="\n",
    )


def _adapt_grok_agents(agents_dir: Path) -> None:
    if not agents_dir.is_dir():
        return
    for path in agents_dir.glob("*.toml"):
        path.unlink()
    for path in agents_dir.glob("*.md"):
        _omit_nongrok_model_lines(path)


def _stage_grok_plugin(plugin: str, stage: Path) -> Path:
    source = stage / "claude-local" / "plugins" / plugin
    dest = stage / "grok-local" / "plugins" / plugin
    dest.parent.mkdir(parents=True, exist_ok=True)
    releases = stage / "releases"
    releases.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=stage) as work:
        temp = Path(work)
        build = temp / plugin
        shutil.copytree(source, build)
        _adapt_grok_agents(build / "agents")
        release = releases / f"grok-{plugin}-{content_token(build)}"
        if not release.exists():
            build.rename(release)
        moved: Path | None = None
        if dest.exists() and not dest.is_symlink():
            leftover = releases / f"grok-{plugin}-prior-{content_token(dest)}"
            suffix = 1
            while leftover.exists():
                leftover = (
                    releases / f"grok-{plugin}-prior-{content_token(dest)}-{suffix}"
                )
                suffix += 1
            dest.rename(leftover)
            moved = leftover
        pointer = temp / "pointer"
        try:
            pointer.symlink_to(os.path.relpath(release, dest.parent))
            pointer.replace(dest)
        except OSError:
            if moved is not None and not dest.exists():
                moved.rename(dest)
            raise
    return dest


def _install_grok_plugin(root: Path) -> None:
    run_command(("grok", "plugin", "install", str(root), "--trust"))
    run_command(
        (
            "bash",
            str(root / "hooks" / "grok" / "install_grok_hooks.sh"),
            "--plugin-root",
            str(root),
        )
    )


def _register_grok(plugins: Sequence[str], stage: Path, *, uninstall: bool) -> None:
    for plugin in plugins:
        if uninstall:
            _remove_grok_duplicates(plugin)
            _remove_grok_hook(plugin)
            continue
        root = _stage_grok_plugin(plugin, stage)
        _remove_grok_duplicates(plugin)
        _install_grok_plugin(root)
    if not uninstall:
        verify_installed(("grok", "plugin", "list", "--json"), plugins)


def _remove_grok_hook(plugin: str) -> None:
    configured = os.environ.get("GROK_HOME")
    grok_home = Path(configured) if configured else Path.home() / ".grok"
    (grok_home / "hooks" / f"{plugin}-gate.json").unlink(missing_ok=True)


def _remove_grok_duplicates(plugin: str) -> None:
    while True:
        keys = _grok_repo_keys(
            records(run_json(("grok", "plugin", "list", "--json")), "plugins"), plugin
        )
        if not keys:
            return
        _grok_uninstall(keys[0], plugin)
        remaining = _grok_repo_keys(
            records(run_json(("grok", "plugin", "list", "--json")), "plugins"), plugin
        )
        if len(remaining) >= len(keys):
            raise RuntimeError(f"Grok did not remove an entry for {plugin}")


def _grok_repo_keys(items: Sequence[object], plugin: str) -> list[str]:
    matched = [r for r in items if is_object_dict(r) and r.get("name") == plugin]
    return [
        key if isinstance(key, str) else plugin
        for key in (record.get("repo_key") for record in matched)
    ]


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
