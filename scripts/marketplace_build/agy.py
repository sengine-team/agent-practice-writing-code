"""Convert a host-neutral plugin into Antigravity's standalone layout."""

from __future__ import annotations

import contextlib
import shutil
from typing import TYPE_CHECKING

from json_io import JsonObject, read_json_object, write_json

from .files import copy_tree

if TYPE_CHECKING:
    from pathlib import Path


def stage_agy_plugin(
    plugin_dir: Path,
    plugin_root: Path,
    *,
    ignored_files: frozenset[Path] | None = None,
) -> None:
    """Convert a host-neutral plugin into Antigravity's standalone layout."""
    with contextlib.suppress(FileNotFoundError):
        shutil.rmtree(plugin_root / "hooks")
    copy_tree(
        plugin_dir / "hooks" / "common",
        plugin_root / "hooks" / "common",
        ignored_files=ignored_files,
    )
    _adapt_agy_agents(plugin_root / "agents")
    _trim_agy_skills(plugin_root / "skills")


def write_agy_metadata(plugin_dir: Path, plugin_root: Path, version: str) -> None:
    source = read_json_object(plugin_dir / ".claude-plugin" / "plugin.json")
    name = str(source["name"])
    manifest: JsonObject = {
        "name": name,
        "version": version,
        "description": str(source["description"]),
        "logo": "assets/logo.svg",
    }
    write_json(plugin_root / ".antigravity-plugin" / "plugin.json", manifest)
    write_json(plugin_root / "hooks.json", _agy_hooks(name))
    logo = plugin_root / "assets" / "logo.svg"
    logo.parent.mkdir(exist_ok=True)
    logo.write_text(_agy_logo(), encoding="utf-8", newline="\n")


def _trim_agy_skills(skills_dir: Path) -> None:
    """Keep each loaded skill below Antigravity's 24 KiB loader limit."""
    max_bytes = 23_500
    for path in skills_dir.rglob("SKILL.md"):
        source = path.read_text(encoding="utf-8")
        if len(source.encode()) <= max_bytes:
            continue
        prefix = source.encode()[:max_bytes].decode("utf-8", errors="ignore")
        split_at = prefix.rfind("\n\n")
        cut = split_at if split_at >= 1 else len(prefix)
        reference = _agy_reference_path(path)
        retained = (
            f"{prefix[:cut].rstrip()}\n\n"
            f"Read `{reference.name}` in this directory for the remaining guidance.\n"
        )
        reference.write_text(source, encoding="utf-8", newline="\n")
        path.write_text(retained, encoding="utf-8", newline="\n")


def _agy_reference_path(skill: Path) -> Path:
    candidate = skill.with_name("antigravity-skill-reference.md")
    suffix = 2
    while candidate.exists():
        candidate = skill.with_name(f"antigravity-skill-reference-{suffix}.md")
        suffix += 1
    return candidate


def _adapt_agy_agents(agents_dir: Path) -> None:
    """Keep only Antigravity-readable Markdown agents and normalize their front matter."""
    for path in agents_dir.glob("*.toml"):
        path.unlink()
    for path in agents_dir.glob("*.md"):
        source = path.read_text(encoding="utf-8")
        if not source.startswith("---\n"):
            continue
        front_matter, closing, content = source[4:].partition("---\n")
        if not closing:
            continue
        lines = front_matter.splitlines()
        tools = next(
            (
                line.removeprefix("tools:").strip()
                for line in lines
                if line.startswith("tools:")
            ),
            "Read, Grep, Glob, Bash, Skill",
        )
        fields = [line for line in lines if not line.startswith(("tools:", "model:"))]
        fields.extend((f"tools: [{tools}]", "model: inherit"))
        path.write_text(
            "---\n" + "\n".join(fields) + "\n---\n" + content,
            encoding="utf-8",
            newline="\n",
        )


def _agy_hooks(name: str) -> JsonObject:
    command = f'{name.upper().replace("-", "_")}_HOOK_HOST=agy bash "./hooks/common/post_edit.sh"'
    handler: JsonObject = {"type": "command", "command": command, "timeout": 5}
    return {
        name: {"PostToolUse": [{"matcher": "write_file|edit_file", "hooks": [handler]}]}
    }


def _agy_logo() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" '
        'role="img" aria-label="Agent Practice Writing Code">'
        '<rect width="64" height="64" rx="12" fill="#1f2937"/>'
        '<path d="M16 16h32v8H16zm0 16h32v8H16zm0 16h20v8H16z" fill="#f9fafb"/>'
        "</svg>\n"
    )
