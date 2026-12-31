from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from json_io import read_json_object
from marketplace_build.agy import stage_agy_plugin, write_agy_metadata
from marketplace_build.files import (
    content_token,
    copy_plugin_root_resources,
    copy_tree,
    git_ignored_files,
)
from marketplace_build.layout import BUILD_MARKER, MARKETPLACE_BASENAME, ROOT
from marketplace_build.manifests import (
    stage_claude_plugin,
    stage_codex_plugin,
    write_marketplace,
)
from marketplace_build.target import (
    apply_umask_mode,
    check_target,
    swap_into_place,
    sweep_stale_siblings,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from agent_hash_registry_parse import AgentHashRegistry

DEFAULT_REPO_URL = ""


@dataclass(frozen=True)
class Release:
    """What a build is for: a local install, or a repo pinned to one ref."""

    mode: str
    repo_url: str = ""
    repo_ref: str = ""
    cachebuster: str | None = None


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
        target=target,
        source_root=args.source_root,
        release=Release(args.mode, args.repo_url, args.repo_ref, args.cachebuster),
    )
    print(target)
    return 0


def enumerate_plugins(source_root: Path) -> list[Path]:
    """Return plugin roots in registry order from ``components.toml``."""
    from components import load_components

    registry = source_root / "components.toml"
    return [component.root for component in load_components(registry)]


def build_marketplace(
    *, host: str, target: Path, source_root: Path, release: Release
) -> None:
    if release.mode == "repo":
        _validate_repo_ref_shape(release.repo_ref)
        _reject_repo_url_userinfo(release.repo_url)
    check_target(target, source_root=source_root)
    target.parent.mkdir(parents=True, exist_ok=True)
    sweep_stale_siblings(target)
    # Stage beside the target and build there, so the target is never half built.
    # The swap is two renames (target to old, staging to target); between them the
    # target is briefly missing, and a failure in the second rename restores it.
    staging = Path(
        tempfile.mkdtemp(prefix=f".{target.name}.staging-", dir=target.parent)
    )
    apply_umask_mode(staging)
    try:
        _stage_marketplace(host, staging, source_root, release)
        swap_into_place(staging, target)
    finally:
        if staging.exists():
            shutil.rmtree(staging)


@dataclass(frozen=True, slots=True)
class _StageContext:
    host: str
    source_root: Path
    ignored_files: frozenset[Path]
    registry: AgentHashRegistry | None


def _stage_marketplace(
    host: str, target: Path, source_root: Path, release: Release
) -> None:
    plugins = enumerate_plugins(source_root)
    plugins_root = (source_root / "marketplace" / "plugins").resolve()
    ignored_files = git_ignored_files(
        plugins_root if plugins_root.is_dir() else source_root.resolve()
    )
    registry: AgentHashRegistry | None = None
    if host == "codex":
        from build_agent_hash_registry import REGISTRY_RELPATH, load_registry

        registry = load_registry(source_root / REGISTRY_RELPATH)
    ctx = _StageContext(
        host=host,
        source_root=source_root,
        ignored_files=ignored_files,
        registry=registry,
    )
    for plugin_dir in plugins:
        plugin_root = target / "plugins" / plugin_dir.name
        _stage_payload(ctx, plugin_dir, plugin_root)
        # The local token digests the staged payload plus the source manifest
        # that is rewritten below, so a manifest-only change changes the version.
        version = _plugin_version(plugin_dir, plugin_root, release, host)
        if host == "claude":
            stage_claude_plugin(plugin_dir, plugin_root, version)
        elif host == "codex":
            stage_codex_plugin(plugin_dir, plugin_root, version)
        else:
            write_agy_metadata(plugin_dir, plugin_root, version)
    write_marketplace(target, host, f"{MARKETPLACE_BASENAME}-{release.mode}", plugins)
    (target / BUILD_MARKER).write_text(
        "Agent Practice Writing Code marketplace build artifact\n",
        encoding="utf-8",
        newline="\n",
    )


def _stage_payload(ctx: _StageContext, plugin_dir: Path, plugin_root: Path) -> None:
    """Copy everything the version digest covers, in the host's own layout."""
    plugin_root.mkdir(parents=True)
    for folder in ("skills", "agents", "hooks"):
        copy_tree(
            plugin_dir / folder,
            plugin_root / folder,
            ignored_files=ctx.ignored_files,
        )
    copy_plugin_root_resources(plugin_dir, plugin_root)
    if ctx.host == "codex":
        write_agent_hash_manifest(
            plugin_dir, plugin_root, ctx.source_root, registry=ctx.registry
        )
    if ctx.host == "agy":
        stage_agy_plugin(plugin_dir, plugin_root, ignored_files=ctx.ignored_files)
        write_agy_metadata(plugin_dir, plugin_root, version="")


def write_agent_hash_manifest(
    plugin_dir: Path,
    plugin_root: Path,
    source_root: Path,
    *,
    registry: AgentHashRegistry | None = None,
) -> None:
    # Every sha256 a shipped version of each agent TOML ever had, so the installer
    # can tell a stale shipped copy (refresh it) from a local edit (keep it).
    # Digests come only from the committed release/agent-hashes.json registry —
    # no git history walk at build time (archive / shallow checkouts still work).
    if registry is None:
        from build_agent_hash_registry import REGISTRY_RELPATH, load_registry

        registry = load_registry(source_root / REGISTRY_RELPATH)
    agents_dir = plugin_dir / "agents"
    lines: list[str] = []
    for toml in sorted(agents_dir.glob("*.toml")):
        rel = toml.relative_to(source_root).as_posix()
        with toml.open("rb") as handle:
            current = hashlib.file_digest(handle, "sha256").hexdigest()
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
        manifest.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def _plugin_version(
    plugin_dir: Path,
    staged: Path,
    release: Release,
    host: str = "claude",
) -> str:
    # The plugin's .claude-plugin/plugin.json `version` is the canonical version for ALL hosts;
    # a Codex-only or version-skewed plugin would require a conscious future change here.
    base = str(
        read_json_object(plugin_dir / ".claude-plugin" / "plugin.json")["version"]
    )
    if release.mode == "repo":
        match = re.fullmatch(
            r"v?(\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?)", release.repo_ref
        )
        if match:
            return match.group(1)
        return f"{base}+repo.{_version_token(release.repo_ref)}"
    manifest_host = "claude" if host == "agy" else host
    manifest = plugin_dir / f".{manifest_host}-plugin" / "plugin.json"
    token = release.cachebuster or content_token(staged, extra=(manifest,))
    return f"{base}+local.{token}"


def _version_token(value: str) -> str:
    token = re.sub(r"[^A-Za-z0-9-]+", "-", value).strip("-")
    return token or "ref"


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
