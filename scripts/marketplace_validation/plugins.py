"""Per-plugin entry, manifest and directory checks for staged plugins."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .common import expect, json_object, read_json
from .hooks import validate_codex_hooks

if TYPE_CHECKING:
    from pathlib import Path

    from .common import JsonObject

ALLOWED_INSTALLATION_POLICIES: frozenset[str] = frozenset(
    {"NOT_AVAILABLE", "AVAILABLE", "INSTALLED_BY_DEFAULT"}
)
CODEX_ALLOWED_MANIFEST_KEYS: frozenset[str] = frozenset(
    {
        "name",
        "version",
        "description",
        "author",
        "homepage",
        "repository",
        "license",
        "keywords",
        "skills",
        "apps",
        "mcpServers",
        "hooks",
        "interface",
    }
)


def validate_claude_plugin_entry(
    entry: JsonObject, target: Path, errors: list[str]
) -> None:
    name_val = entry.get("name")
    if not isinstance(name_val, str):
        errors.append(f"{target} plugin entry name must be a string")
        return
    name = name_val
    expect(
        entry.get("source") == f"./plugins/{name}",
        f"{target} plugin {name} source must be ./plugins/{name}",
        errors,
    )
    plugin_root = target / "plugins" / name
    manifest_path = plugin_root / ".claude-plugin" / "plugin.json"
    manifest = read_json(manifest_path, errors)
    if manifest is None:
        return
    _validate_manifest_common(manifest, manifest_path, errors)
    _validate_plugin_dirs(plugin_root, host="claude", errors=errors)
    _validate_managed_runtime_resources(name, plugin_root, host="claude", errors=errors)


def validate_codex_plugin_entry(
    entry: JsonObject, target: Path, errors: list[str]
) -> None:
    name_val = entry.get("name")
    if not isinstance(name_val, str):
        errors.append(f"{target} plugin entry name must be a string")
        return
    name = name_val
    source = json_object(entry.get("source"), f"{target} plugin {name} source", errors)
    if source is not None:
        expect(
            source.get("source") == "local",
            f"{target} plugin {name} source.source must be local",
            errors,
        )
        expect(
            source.get("path") == f"./plugins/{name}",
            f"{target} plugin {name} source.path must be ./plugins/{name}",
            errors,
        )
    policy = json_object(entry.get("policy"), f"{target} plugin {name} policy", errors)
    if policy is not None:
        installation = policy.get("installation")
        expect(
            installation in ALLOWED_INSTALLATION_POLICIES,
            f"{target} plugin {name} policy.installation must be one of "
            f"{sorted(ALLOWED_INSTALLATION_POLICIES)}",
            errors,
        )
    expect(
        "category" in entry,
        f"{target} plugin {name} must have category",
        errors,
    )
    plugin_root = target / "plugins" / name
    manifest_path = plugin_root / ".codex-plugin" / "plugin.json"
    manifest = read_json(manifest_path, errors)
    if manifest is None:
        return
    _validate_manifest_common(manifest, manifest_path, errors)
    _validate_codex_manifest_extras(manifest, manifest_path, errors)
    validate_codex_hooks(manifest, manifest_path, plugin_root, errors)
    _validate_plugin_dirs(plugin_root, host="codex", errors=errors)
    _validate_managed_runtime_resources(name, plugin_root, host="codex", errors=errors)


def _validate_managed_runtime_resources(
    name: str, plugin_root: Path, *, host: str, errors: list[str]
) -> None:
    if name != "adversarial-review":
        return
    ordinary_skill = plugin_root / "skills" / name
    security_skill = plugin_root / "skills" / "security-adversarial-review"
    required = (
        ordinary_skill / "SKILL.md",
        security_skill / "SKILL.md",
        security_skill / "scripts" / "review_protocol.py",
        security_skill / "schemas" / "request.json",
        security_skill / "schemas" / "result.json",
        security_skill / "adapters" / "code-v1.json",
        security_skill / "adapters" / "decision-v1.json",
        security_skill / "references" / "hostile-content.md",
        security_skill / "references" / "prompt-templates" / "focused-reviewer.md",
        security_skill / "assets" / "review.gitignore",
    )
    for path in required:
        expect(path.is_file(), f"{path} missing managed runtime resource", errors)
    ordinary_entries: set[str] = (
        {path.name for path in ordinary_skill.iterdir()}
        if ordinary_skill.is_dir()
        else set()
    )
    expect(
        ordinary_entries == {"SKILL.md"},
        f"{ordinary_skill} must contain only SKILL.md",
        errors,
    )
    for directory in ("scripts", "schemas", "adapters", "references"):
        path = ordinary_skill / directory
        expect(
            not path.exists(),
            f"{path} must not be bundled with the ordinary skill",
            errors,
        )
    suffix = ".md" if host == "claude" else ".toml"
    agents = plugin_root / "agents"
    for path in agents.glob(f"*{suffix}"):
        expect(
            path.name.startswith(f"{name}-"),
            f"{path} agent filename must be namespaced with {name}-",
            errors,
        )


def _validate_manifest_common(
    manifest: JsonObject, path: Path, errors: list[str]
) -> None:
    expect(
        isinstance(manifest.get("name"), str), f"{path} name must be a string", errors
    )
    expect(
        isinstance(manifest.get("version"), str),
        f"{path} version must be a string",
        errors,
    )
    expect(
        isinstance(manifest.get("description"), str),
        f"{path} description must be a string",
        errors,
    )
    expect(
        manifest.get("skills") == "./skills/",
        f"{path} skills must be ./skills/",
        errors,
    )
    expect(
        "mcpServers" not in manifest,
        f"{path} must not have mcpServers",
        errors,
    )


def _validate_codex_manifest_extras(
    manifest: JsonObject, path: Path, errors: list[str]
) -> None:
    expect(
        "agents" not in manifest,
        f"{path} must not have agents key",
        errors,
    )
    disallowed = set(manifest.keys()) - CODEX_ALLOWED_MANIFEST_KEYS
    expect(
        not disallowed,
        f"{path} has disallowed keys: {sorted(disallowed)}",
        errors,
    )


def _validate_plugin_dirs(plugin_root: Path, *, host: str, errors: list[str]) -> None:
    skills_dir = plugin_root / "skills"
    agents_dir = plugin_root / "agents"
    # A plugin must contribute something: skills, agents, or both. Skills-only
    # plugins (e.g. a script-backed utility) and agents-only plugins are both
    # legitimate; what we reject is an empty plugin that contributes neither.
    expect(
        skills_dir.is_dir() or agents_dir.is_dir(),
        f"{plugin_root} must contain a skills/ or agents/ directory",
        errors,
    )
    if not agents_dir.is_dir():
        return
    if host == "claude":
        md_files = list(agents_dir.glob("*.md"))
        expect(
            len(md_files) >= 1,
            f"{plugin_root} agents/ must contain at least one .md file",
            errors,
        )
    else:
        toml_files = list(agents_dir.glob("*.toml"))
        expect(
            len(toml_files) >= 1,
            f"{plugin_root} agents/ must contain at least one .toml file",
            errors,
        )
