"""Stage, install and remove Writing Code plugins in Grok."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from install_host_cli import run_command, run_json, verify_installed
from install_records import records
from json_io import is_object_dict
from marketplace_files import content_token

if TYPE_CHECKING:
    from collections.abc import Sequence


def register_grok(plugins: Sequence[str], stage: Path, *, uninstall: bool) -> None:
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


def _adapt_grok_agents(agents_dir: Path) -> None:
    if not agents_dir.is_dir():
        return
    for path in agents_dir.glob("*.toml"):
        path.unlink()
    for path in agents_dir.glob("*.md"):
        _omit_nongrok_model_lines(path)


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


def _is_nongrok_model_line(line: str) -> bool:
    if not line.startswith("model:"):
        return False
    value = line.removeprefix("model:").strip().strip("\"'")
    return not (value.startswith("grok-") and value != "grok-4.6")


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
