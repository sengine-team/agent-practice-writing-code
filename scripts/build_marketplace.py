from __future__ import annotations

import argparse
import glob
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from json_io import JsonObject, JsonValue, read_json_object, write_json

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

ROOT = Path(__file__).resolve().parents[1]
MARKETPLACE_BASENAME = "agent-practice-writing-code"
MARKETPLACE_AUTHOR = "Agent Practice Writing Code Contributors"
BUILD_MARKER = ".agent-practice-writing-code-marketplace-build"
DEFAULT_REPO_URL = ""
PLUGIN_ROOT_RESOURCES: dict[str, tuple[str, ...]] = {
    "writing-python": ("review-policy.json",),
    "writing-bash": ("review-policy.json",),
    "writing-posix-shell": ("review-policy.json",),
    "writing-typescript": ("review-policy.json",),
    "writing-cpp": ("review-policy.json",),
    "writing-rust": ("review-policy.json",),
}

# Tool caches and dependency trees never belong in a shipped plugin, and would
# make the content-derived version change whenever a linter ran.
IGNORED_NAMES = (
    "__pycache__",
    "*.pyc",
    "*.pyo",
    ".pytest_cache",
    ".ruff_cache",
    ".complexipy_cache",
    ".mypy_cache",
    "target",
    "node_modules",
    ".venv",
)


@dataclass(frozen=True)
class VersionPolicy:
    """How a staged plugin's version is derived: build mode, ref and optional cache buster."""

    mode: str
    repo_ref: str
    cachebuster: str | None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Stage an Agent Practice Writing Code marketplace."
    )
    parser.add_argument("--host", choices=("agy", "codex", "claude"), required=True)
    parser.add_argument("--mode", choices=("local", "repo"), required=True)
    parser.add_argument("--target", type=Path, default=None)
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument("--repo-url", default=DEFAULT_REPO_URL)
    parser.add_argument("--repo-ref", default="v0.1.0")
    parser.add_argument("--cachebuster", default=None)
    args = parser.parse_args(argv)
    target = args.target or ROOT / "dist" / f"{args.host}-{args.mode}"
    build_marketplace(
        host=args.host,
        mode=args.mode,
        target=target,
        source_root=args.source_root,
        repo_url=args.repo_url,
        repo_ref=args.repo_ref,
        cachebuster=args.cachebuster,
    )
    print(target)
    return 0


def enumerate_plugins(source_root: Path) -> list[Path]:
    """Return plugin roots in registry order from ``components.toml``."""
    from components import load_components

    registry = source_root / "components.toml"
    return [component.root for component in load_components(registry)]


def build_marketplace(
    *,
    host: str,
    mode: str,
    target: Path,
    source_root: Path,
    repo_url: str,
    repo_ref: str,
    cachebuster: str | None,
) -> None:
    if mode == "repo":
        _validate_repo_ref_shape(repo_ref)
        _reject_repo_url_userinfo(repo_url)
    _check_target(target, source_root=source_root)
    target.parent.mkdir(parents=True, exist_ok=True)
    _sweep_stale_siblings(target)
    # Stage beside the target and build there, so the target is never half built.
    # The swap is two renames (target to old, staging to target); between them the
    # target is briefly missing, and a failure in the second rename restores it.
    staging = Path(
        tempfile.mkdtemp(prefix=f".{target.name}.staging-", dir=target.parent)
    )
    _apply_umask_mode(staging)
    try:
        _stage_marketplace(
            host=host,
            target=staging,
            source_root=source_root,
            version_policy=VersionPolicy(mode, repo_ref, cachebuster),
        )
        _swap_into_place(staging, target)
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def _stage_marketplace(
    *,
    host: str,
    target: Path,
    source_root: Path,
    version_policy: VersionPolicy,
) -> None:
    marketplace_name = f"{MARKETPLACE_BASENAME}-{version_policy.mode}"
    claude_entries: list[JsonValue] = []
    codex_entries: list[JsonValue] = []
    for plugin_dir in enumerate_plugins(source_root):
        name = plugin_dir.name
        plugin_root = target / "plugins" / name
        plugin_root.mkdir(parents=True)
        _copy_tree(plugin_dir / "skills", plugin_root / "skills")
        _copy_tree(plugin_dir / "agents", plugin_root / "agents")
        # Host-neutral hook scripts + Claude hooks.json (if present). Without this,
        # PostToolUse never reaches the install payload (Phase A writing-python).
        _copy_tree(plugin_dir / "hooks", plugin_root / "hooks")
        _copy_plugin_root_resources(plugin_dir, plugin_root)
        if host == "codex":
            write_agent_hash_manifest(plugin_dir, plugin_root, source_root)
        if host == "agy":
            _stage_agy_plugin(plugin_dir, plugin_root)
            _write_agy_metadata(plugin_dir, plugin_root, version="")
        # The local token digests the staged payload plus the source manifest
        # that is rewritten below, so a manifest-only change changes the version.
        version = _plugin_version(plugin_dir, plugin_root, version_policy, host)
        if host == "claude":
            _stage_claude_plugin(plugin_dir, plugin_root, version)
            claude_entries.append(_claude_entry(name, plugin_dir))
        elif host == "codex":
            _stage_codex_plugin(plugin_dir, plugin_root, version)
            codex_entries.append(_codex_entry(name))
        else:
            _write_agy_metadata(plugin_dir, plugin_root, version)
    if host == "claude":
        write_json(
            target / ".claude-plugin" / "marketplace.json",
            _claude_marketplace(marketplace_name, claude_entries),
        )
    elif host == "codex":
        write_json(
            target / ".agents" / "plugins" / "marketplace.json",
            _codex_marketplace(marketplace_name, codex_entries),
        )
    (target / BUILD_MARKER).write_text(
        "Agent Practice Writing Code marketplace build artifact\n", encoding="utf-8"
    )


def _stage_claude_plugin(plugin_dir: Path, plugin_root: Path, version: str) -> None:
    manifest = read_json_object(plugin_dir / ".claude-plugin" / "plugin.json")
    manifest["version"] = version
    manifest.setdefault("author", {"name": MARKETPLACE_AUTHOR})
    write_json(plugin_root / ".claude-plugin" / "plugin.json", manifest)


def _stage_codex_plugin(plugin_dir: Path, plugin_root: Path, version: str) -> None:
    manifest = read_json_object(plugin_dir / ".codex-plugin" / "plugin.json")
    manifest["version"] = version
    manifest.pop(
        "agents", None
    )  # Codex schema rejects it; agents go to ~/.codex/agents/ at install
    write_json(plugin_root / ".codex-plugin" / "plugin.json", manifest)


def _stage_agy_plugin(plugin_dir: Path, plugin_root: Path) -> None:
    """Convert a host-neutral plugin into Antigravity's standalone layout."""
    hooks_dir = plugin_root / "hooks"
    if hooks_dir.exists():
        shutil.rmtree(hooks_dir)
    _copy_tree(plugin_dir / "hooks" / "common", plugin_root / "hooks" / "common")
    _adapt_agy_agents(plugin_root / "agents")
    _trim_agy_skills(plugin_root / "skills")


def _trim_agy_skills(skills_dir: Path) -> None:
    """Keep each loaded skill below Antigravity's 24 KiB loader limit."""
    max_bytes = 23_500
    for path in skills_dir.rglob("SKILL.md"):
        source = path.read_text(encoding="utf-8")
        if len(source.encode()) <= max_bytes:
            continue
        prefix = source.encode()[:max_bytes].decode("utf-8", errors="ignore")
        split_at = prefix.rfind("\n\n")
        if split_at < 1:
            split_at = len(prefix)
        reference = _agy_reference_path(path)
        retained = prefix[:split_at].rstrip() + "\n\n"
        retained += (
            f"Read `{reference.name}` in this directory for the remaining guidance.\n"
        )
        reference.write_text(source, encoding="utf-8")
        path.write_text(retained, encoding="utf-8")


def _agy_reference_path(skill: Path) -> Path:
    candidate = skill.with_name("antigravity-skill-reference.md")
    suffix = 2
    while candidate.exists():
        candidate = skill.with_name(f"antigravity-skill-reference-{suffix}.md")
        suffix += 1
    return candidate


def _write_agy_metadata(plugin_dir: Path, plugin_root: Path, version: str) -> None:
    source = read_json_object(plugin_dir / ".claude-plugin" / "plugin.json")
    name = str(source["name"])
    description = str(source["description"])
    write_json(
        plugin_root / ".antigravity-plugin" / "plugin.json",
        {
            "name": name,
            "version": version,
            "description": description,
            "logo": "assets/logo.svg",
        },
    )
    write_json(plugin_root / "hooks.json", _agy_hooks(name))
    logo = plugin_root / "assets" / "logo.svg"
    logo.parent.mkdir(exist_ok=True)
    logo.write_text(_agy_logo(), encoding="utf-8")


def _adapt_agy_agents(agents_dir: Path) -> None:
    """Keep only Antigravity-readable Markdown agents and normalize their front matter."""
    for path in agents_dir.glob("*.toml"):
        path.unlink()
    for path in agents_dir.glob("*.md"):
        source = path.read_text(encoding="utf-8")
        if not source.startswith("---\n"):
            continue
        front_matter, closing, content = source[len("---\n") :].partition("---\n")
        if not closing:
            continue
        fields = [
            line
            for line in front_matter.splitlines()
            if not line.startswith(("tools:", "model:"))
        ]
        tools = _agy_agent_tools(front_matter)
        fields.append(f"tools: [{tools}]")
        fields.append("model: inherit")
        path.write_text(
            "---\n" + "\n".join(fields) + "\n---\n" + content, encoding="utf-8"
        )


def _agy_agent_tools(front_matter: str) -> str:
    for line in front_matter.splitlines():
        if line.startswith("tools:"):
            return line.removeprefix("tools:").strip()
    return "Read, Grep, Glob, Bash, Skill"


def _agy_hooks(name: str) -> JsonObject:
    environment = name.upper().replace("-", "_") + "_HOOK_HOST=agy"
    command = f'{environment} bash "./hooks/common/post_edit.sh"'
    return {
        name: {
            "PostToolUse": [
                {
                    "matcher": "write_file|edit_file",
                    "hooks": [{"type": "command", "command": command, "timeout": 5}],
                }
            ]
        }
    }


def _agy_logo() -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" '
        'role="img" aria-label="Agent Practice Writing Code">'
        '<rect width="64" height="64" rx="12" fill="#1f2937"/>'
        '<path d="M16 16h32v8H16zm0 16h32v8H16zm0 16h20v8H16z" fill="#f9fafb"/>'
        "</svg>\n"
    )


def write_agent_hash_manifest(
    plugin_dir: Path, plugin_root: Path, source_root: Path
) -> None:
    # Every sha256 a shipped version of each agent TOML ever had, so the installer
    # can tell a stale shipped copy (refresh it) from a local edit (keep it).
    # Digests come only from the committed release/agent-hashes.json registry —
    # no git history walk at build time (archive / shallow checkouts still work).
    from build_agent_hash_registry import REGISTRY_RELPATH, load_registry

    registry = load_registry(source_root / REGISTRY_RELPATH)
    agents_dir = plugin_dir / "agents"
    lines: list[str] = []
    for toml in sorted(agents_dir.glob("*.toml")):
        rel = toml.relative_to(source_root).as_posix()
        current = hashlib.sha256(toml.read_bytes()).hexdigest()
        digests = registry["agents"].get(rel)
        if digests is None:
            raise ValueError(
                f"agent hash registry missing entry for {rel}; "
                "run python3 scripts/build_agent_hash_registry.py --write"
            )
        if current not in digests:
            raise ValueError(
                f"current digest for {rel} not in agent hash registry; "
                "run python3 scripts/build_agent_hash_registry.py --write"
            )
        lines.extend(f"{digest}  {toml.name}" for digest in digests)
    if lines:
        manifest = plugin_root / "agents" / "agent-hashes.txt"
        manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")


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


def _git_ignored_files(source: Path) -> frozenset[Path]:
    """Untracked files and wholly ignored directories under *source*; empty outside a git checkout."""
    result = subprocess.run(
        [
            "git",
            "-C",
            str(source),
            "ls-files",
            "--others",
            "--ignored",
            "--directory",
            "--exclude-standard",
            "-z",
            "--full-name",
            "--",
            ".",
        ],
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        return frozenset()
    top = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "--show-toplevel"],
        check=False,
        capture_output=True,
        text=True,
    )
    if top.returncode != 0:
        return frozenset()
    root = Path(top.stdout.strip())
    return frozenset(root / raw.decode() for raw in result.stdout.split(b"\0") if raw)


def _copy_ignore(source: Path) -> Callable[[str, list[str]], set[str]]:
    by_name = shutil.ignore_patterns(*IGNORED_NAMES)
    ignored_files = _git_ignored_files(source)

    def ignore(directory: str, names: list[str]) -> set[str]:
        skipped = set(by_name(directory, names))
        skipped.update(name for name in names if Path(directory, name) in ignored_files)
        return skipped

    return ignore


def _copy_tree(source: Path, dest: Path) -> None:
    if not source.is_dir():
        return
    shutil.copytree(source, dest, ignore=_copy_ignore(source.resolve()))
    # Read-only release caches preserve mode bits through copytree; staged
    # marketplace trees must stay writable for follow-on manifests and edits.
    _ensure_tree_owner_writable(dest)


def _copy_plugin_root_resources(plugin_dir: Path, plugin_root: Path) -> None:
    for name in PLUGIN_ROOT_RESOURCES.get(plugin_dir.name, ()):
        source = plugin_dir / name
        if source.is_file():
            dest = plugin_root / name
            shutil.copy2(source, dest)
            mode = dest.stat().st_mode
            dest.chmod(stat.S_IMODE(mode) | stat.S_IWUSR)


def _ensure_tree_owner_writable(root: Path) -> None:
    """Grant owner write on every non-symlink path under *root* (and *root*)."""
    if not root.exists():
        return
    if not root.is_symlink():
        mode = root.lstat().st_mode
        root.chmod(stat.S_IMODE(mode) | stat.S_IWUSR)
    for path in root.rglob("*"):
        if path.is_symlink():
            continue
        mode = path.lstat().st_mode
        path.chmod(stat.S_IMODE(mode) | stat.S_IWUSR)


def _plugin_version(
    plugin_dir: Path,
    staged: Path,
    policy: VersionPolicy,
    host: str = "claude",
) -> str:
    # The plugin's .claude-plugin/plugin.json `version` is the canonical version for ALL hosts;
    # a Codex-only or version-skewed plugin would require a conscious future change here.
    base = str(
        read_json_object(plugin_dir / ".claude-plugin" / "plugin.json")["version"]
    )
    if policy.mode == "repo":
        match = re.fullmatch(
            r"v?(\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?)", policy.repo_ref
        )
        if match:
            return match.group(1)
        return f"{base}+repo.{_version_token(policy.repo_ref)}"
    manifest_host = "claude" if host == "agy" else host
    manifest = plugin_dir / f".{manifest_host}-plugin" / "plugin.json"
    token = policy.cachebuster or content_token(staged, extra=(manifest,))
    return f"{base}+local.{token}"


def _version_token(value: str) -> str:
    token = re.sub(r"[^A-Za-z0-9-]+", "-", value).strip("-")
    return token or "ref"


def content_token(staged: Path, extra: Sequence[Path] = ()) -> str:
    """Digest of the staged plugin payload, stable across rebuilds of the same content.

    This token must change when the plugin's content changes and stay identical when it
    does not. It used to be a timestamp plus ``time.time_ns()``, which produced a new
    version on every build even from byte-identical source. Each host then installed the
    plugin into a new version-stamped directory and deleted the old one, so any session
    already open still resolved hook commands against the removed directory and every
    hook died with exit 127 until the session was restarted.
    """
    digest = hashlib.sha256()
    for path in sorted(p for p in staged.rglob("*") if p.is_file()):
        digest.update(path.relative_to(staged).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    # Source files that are rewritten into the staged tree after the token is taken.
    for path in extra:
        digest.update(b"source:" + path.name.encode() + b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def _check_target(target: Path, *, source_root: Path = ROOT) -> None:
    """Refuse a target that must never be replaced. Removes nothing."""
    resolved = target.resolve(strict=False)
    dist = (source_root / "dist").resolve()
    if _is_dangerous_target(resolved, source_root=source_root):
        raise ValueError(f"refusing to build plugin into unsafe target: {target}")
    if target.exists():
        marker = target / BUILD_MARKER
        if not _is_under(resolved, dist) and not marker.is_file():
            raise ValueError(
                f"refusing to remove existing unmarked target outside dist/: {target}"
            )


def _apply_umask_mode(directory: Path) -> None:
    """Give a ``mkdtemp`` directory (mode 0700) the permissions ``mkdir`` would."""
    umask = os.umask(0)
    _ = os.umask(umask)
    directory.chmod(0o777 & ~umask)


def _sweep_stale_siblings(target: Path) -> None:
    """Remove staging and old directories a killed build left beside *target*."""
    name = glob.escape(target.name)
    for kind in ("staging", "old"):
        for stale in target.parent.glob(f".{name}.{kind}-*"):
            if stale.is_dir() and not stale.is_symlink():
                shutil.rmtree(stale, ignore_errors=True)


def _swap_into_place(staging: Path, target: Path) -> None:
    """Replace *target* with *staging* by rename, restoring the old tree on failure."""
    if not target.exists():
        staging.rename(target)
        return
    old = Path(tempfile.mkdtemp(prefix=f".{target.name}.old-", dir=target.parent))
    old.rmdir()
    target.rename(old)
    try:
        staging.rename(target)
    except OSError:
        old.rename(target)
        raise
    shutil.rmtree(old)


def _is_dangerous_target(path: Path, *, source_root: Path = ROOT) -> bool:
    home = Path.home().resolve()
    root = source_root.resolve()
    dist = (source_root / "dist").resolve()
    return path in {Path(path.anchor), home, root, dist}


def _is_under(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
    except ValueError:
        return False
    return True


def _validate_repo_ref_shape(repo_ref: str) -> None:
    if repo_ref.startswith("refs/heads/"):
        raise ValueError(
            f"repo-pinned ref must be a semver tag or full commit SHA, not {repo_ref}"
        )
    if re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+([-.+][A-Za-z0-9.-]+)?", repo_ref):
        return
    if re.fullmatch(r"[0-9a-fA-F]{40}", repo_ref):
        return
    raise ValueError(
        f"repo-pinned ref must be a semver tag or full commit SHA: {repo_ref}"
    )


def _reject_repo_url_userinfo(repo_url: str) -> None:
    raw_url = repo_url.removeprefix("git+")
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", raw_url) and (
        "@" in raw_url.rsplit("://", 1)[1].split("/", 1)[0]
        or "?" in raw_url
        or "#" in raw_url
    ):
        raise ValueError(
            "repo URL must not include credentials, query strings, or fragments;"
            " use SSH git@host:path syntax or a credential helper"
        )
    if re.match(r"^[^/@]+@[^:]+:.+", raw_url) and not raw_url.startswith("git@"):
        raise ValueError(
            "repo URL scp-style user must be 'git';"
            " use a credential helper for private HTTPS access"
        )


if __name__ == "__main__":
    sys.exit(main())
