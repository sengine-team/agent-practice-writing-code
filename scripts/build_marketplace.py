from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from typing import TypeGuard

ROOT = Path(__file__).resolve().parents[1]
PLUGINS_DIR = ROOT / "marketplace" / "plugins"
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

type JsonValue = (
    str | int | float | bool | dict[str, "JsonValue"] | list["JsonValue"] | None
)
type JsonObject = dict[str, JsonValue]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Stage an Agent Practice Writing Code marketplace."
    )
    parser.add_argument("--host", choices=("codex", "claude"), required=True)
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
    # Stage beside the target and swap at the end: installed hooks point into the
    # target, so it must never be missing or half built.
    staging = Path(
        tempfile.mkdtemp(prefix=f".{target.name}.staging-", dir=target.parent)
    )
    try:
        _stage_marketplace(
            host=host,
            mode=mode,
            target=staging,
            source_root=source_root,
            repo_ref=repo_ref,
            cachebuster=cachebuster,
        )
        _swap_into_place(staging, target)
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def _stage_marketplace(
    *,
    host: str,
    mode: str,
    target: Path,
    source_root: Path,
    repo_ref: str,
    cachebuster: str | None,
) -> None:
    marketplace_name = f"{MARKETPLACE_BASENAME}-{mode}"
    claude_entries: list[JsonValue] = []
    codex_entries: list[JsonValue] = []
    for plugin_dir in enumerate_plugins(source_root):
        name = plugin_dir.name
        plugin_root = target / "plugins" / name
        plugin_root.mkdir(parents=True)
        _copy_tree(plugin_dir / "skills", plugin_root / "skills")
        _copy_tree(plugin_dir / "agents", plugin_root / "agents")
        _copy_tree(plugin_dir / "tools", plugin_root / "tools")
        _copy_tree(plugin_dir / "scripts", plugin_root / "scripts")
        # Data files the scripts read at run time.
        _copy_tree(plugin_dir / "rules", plugin_root / "rules")
        # Host-neutral hook scripts + Claude hooks.json (if present). Without this,
        # PostToolUse never reaches the install payload (Phase A writing-python).
        _copy_tree(plugin_dir / "hooks", plugin_root / "hooks")
        _copy_plugin_root_resources(plugin_dir, plugin_root)
        if host == "claude":
            # Output styles are a Claude-native, plugin-shipped always-on mechanism; Codex has no
            # equivalent (its always-on lives in ~/.codex/AGENTS.md, wired by install.sh).
            _copy_tree(plugin_dir / "output-styles", plugin_root / "output-styles")
        # Version last, so the local token digests exactly what ships.
        version = _plugin_version(
            plugin_dir,
            plugin_root,
            mode=mode,
            repo_ref=repo_ref,
            cachebuster=cachebuster,
        )
        if host == "claude":
            _stage_claude_plugin(plugin_dir, plugin_root, version)
            claude_entries.append(_claude_entry(name, plugin_dir))
        else:
            _stage_codex_plugin(plugin_dir, plugin_root, version)
            _write_agent_hash_manifest(plugin_dir, plugin_root, source_root)
            codex_entries.append(_codex_entry(name))
    if host == "claude":
        _write_json(
            target / ".claude-plugin" / "marketplace.json",
            _claude_marketplace(marketplace_name, claude_entries),
        )
    else:
        _write_json(
            target / ".agents" / "plugins" / "marketplace.json",
            _codex_marketplace(marketplace_name, codex_entries),
        )
    (target / BUILD_MARKER).write_text(
        "Agent Practice Writing Code marketplace build artifact\n", encoding="utf-8"
    )


def _stage_claude_plugin(plugin_dir: Path, plugin_root: Path, version: str) -> None:
    manifest = _read_json(plugin_dir / ".claude-plugin" / "plugin.json")
    manifest["version"] = version
    manifest.setdefault("author", {"name": MARKETPLACE_AUTHOR})
    _write_json(plugin_root / ".claude-plugin" / "plugin.json", manifest)


def _stage_codex_plugin(plugin_dir: Path, plugin_root: Path, version: str) -> None:
    manifest = _read_json(plugin_dir / ".codex-plugin" / "plugin.json")
    manifest["version"] = version
    manifest.pop(
        "agents", None
    )  # Codex schema rejects it; agents go to ~/.codex/agents/ at install
    _write_json(plugin_root / ".codex-plugin" / "plugin.json", manifest)


def _write_agent_hash_manifest(
    plugin_dir: Path, plugin_root: Path, source_root: Path
) -> None:
    # Every sha256 a shipped version of each agent TOML ever had, so install.sh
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
    src = _read_json(plugin_dir / ".claude-plugin" / "plugin.json")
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
    """Untracked files git ignores under *source*; empty outside a git checkout."""
    result = subprocess.run(
        [
            "git",
            "-C",
            str(source),
            "ls-files",
            "--others",
            "--ignored",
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
    *,
    mode: str,
    repo_ref: str,
    cachebuster: str | None,
) -> str:
    # The plugin's .claude-plugin/plugin.json `version` is the canonical version for ALL hosts;
    # a Codex-only or version-skewed plugin would require a conscious future change here.
    base = str(_read_json(plugin_dir / ".claude-plugin" / "plugin.json")["version"])
    if mode == "repo":
        match = re.fullmatch(r"v?(\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?)", repo_ref)
        return match.group(1) if match else f"{base}+repo.{_version_token(repo_ref)}"
    return f"{base}+local.{cachebuster or _content_token(staged)}"


def _version_token(value: str) -> str:
    token = re.sub(r"[^A-Za-z0-9-]+", "-", value).strip("-")
    return token or "ref"


def _content_token(staged: Path) -> str:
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


def _is_json_object(v: object) -> TypeGuard[JsonObject]:
    # JSON objects always have string keys; isinstance on dict is sufficient here.
    return isinstance(v, dict)


def _read_json(path: Path) -> JsonObject:
    data: object = json.loads(path.read_text(encoding="utf-8"))
    if not _is_json_object(data):
        raise TypeError(f"{path} must contain a JSON object")
    return data


def _write_json(path: Path, data: JsonObject) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
