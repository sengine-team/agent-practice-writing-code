"""Generate and validate the committed historical agent-hash registry.

Build-time staging reads only ``release/agent-hashes.json``. This script is the
only place that walks git history. ``--write`` merges a fresh full-history
generation into the committed file (union of digests), so digests imported from
history this checkout no longer has are never dropped. ``--check`` fails when the
committed file lacks a digest the fresh generation finds, or is not canonical.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from collections.abc import Sequence
    from typing import TypeGuard

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_RELPATH = "release/agent-hashes.json"
SCHEMA = 1
_DIGEST_LEN = 64


class AgentHashRegistry(TypedDict):
    schema: int
    agents: dict[str, list[str]]


def main(
    argv: Sequence[str] | None = None,
    *,
    source_root: Path | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        description="Generate or check the committed agent hash registry."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--write",
        action="store_true",
        help=f"Merge a fresh full-history registry into {REGISTRY_RELPATH}, keeping existing digests.",
    )
    mode.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if the committed registry lacks a digest of a fresh generation.",
    )
    args = parser.parse_args(argv)
    root = source_root if source_root is not None else ROOT
    registry = generate_registry(root)
    path = root / REGISTRY_RELPATH
    if args.write:
        existing = load_registry(path) if path.is_file() else None
        write_registry(merge_registries(existing, registry), path)
        print(path)
        return 0
    check_registry(path, expected=registry)
    print(f"ok: {path}")
    return 0


def generate_registry(source_root: Path) -> AgentHashRegistry:
    """Walk every agent TOML and collect sorted unique historical digests."""
    agents: dict[str, list[str]] = {}
    for rel in _discover_agent_paths(source_root):
        agents[rel] = _historical_digests(source_root, rel)
    return {"schema": SCHEMA, "agents": agents}


def merge_registries(
    existing: AgentHashRegistry | None, fresh: AgentHashRegistry
) -> AgentHashRegistry:
    """Union of digests per agent path; nothing in *existing* is ever dropped."""
    agents: dict[str, list[str]] = {}
    if existing is not None:
        agents.update({rel: list(ds) for rel, ds in existing["agents"].items()})
    for rel, digests in fresh["agents"].items():
        agents[rel] = sorted(set(agents.get(rel, [])) | set(digests))
    return {"schema": SCHEMA, "agents": dict(sorted(agents.items()))}


def write_registry(registry: AgentHashRegistry, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(registry_to_json(registry), encoding="utf-8")


def load_registry(path: Path) -> AgentHashRegistry:
    if not path.is_file():
        raise ValueError(
            f"agent hash registry not found: {path}; "
            "run scripts/build_agent_hash_registry.py --write"
        )
    raw: object = json.loads(path.read_text(encoding="utf-8"))
    return _parse_registry(raw, path=path)


def registry_to_json(registry: AgentHashRegistry) -> str:
    # sort_keys keeps top-level and path keys bytewise-stable.
    return json.dumps(registry, indent=2, sort_keys=True) + "\n"


def check_registry(path: Path, *, expected: AgentHashRegistry) -> None:
    if not path.is_file():
        raise SystemExit(f"agent hash registry missing: {path}")
    committed = path.read_text(encoding="utf-8")
    merged = registry_to_json(merge_registries(load_registry(path), expected))
    if committed != merged:
        raise SystemExit(
            f"agent hash registry out of date: {path}\n"
            "Run: python3 scripts/build_agent_hash_registry.py --write "
            "(it merges, and keeps historical digests)"
        )


def _discover_agent_paths(source_root: Path) -> list[str]:
    plugins = source_root / "marketplace" / "plugins"
    if not plugins.is_dir():
        return []
    paths = [
        path.relative_to(source_root).as_posix()
        for path in plugins.glob("*/agents/*.toml")
        if path.is_file()
    ]
    return sorted(paths)


def _historical_digests(source_root: Path, rel: str) -> list[str]:
    """Collect unique digests for *rel* from the worktree and full git history.

    ``git log`` failures are fatal: a non-zero exit must not let ``--write``
    overwrite the committed registry with current-only digests. Empty history
    is only valid when ``git log`` succeeds and reports no revisions (new path
    never committed).
    """
    digests: set[str] = set()
    current = source_root / rel
    if current.is_file():
        digests.add(_sha256_bytes(current.read_bytes()))

    log = subprocess.run(
        ["git", "-C", str(source_root), "log", "--format=%H", "--", rel],
        check=False,
        capture_output=True,
        text=True,
    )
    if log.returncode != 0:
        err = log.stderr.strip() or f"exit {log.returncode}"
        raise RuntimeError(
            f"git log failed for {rel} under {source_root}: {err}\n"
            "Refusing to generate a registry without full history. "
            "Fix the git walk (or run from a full checkout) before --write."
        )

    for rev in log.stdout.split():
        shown = subprocess.run(
            ["git", "-C", str(source_root), "show", f"{rev}:{rel}"],
            check=False,
            capture_output=True,
        )
        # Deletion commits appear in the log but have no blob at rev:path.
        if shown.returncode == 0:
            digests.add(_sha256_bytes(shown.stdout))
    return sorted(digests)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_registry(raw: object, *, path: Path) -> AgentHashRegistry:
    if not _is_str_object(raw):
        raise ValueError(f"{path}: root must be a JSON object")
    unknown = sorted(set(raw) - {"schema", "agents"})
    if unknown:
        raise ValueError(f"{path}: unknown top-level fields: {unknown}")
    if "schema" not in raw or "agents" not in raw:
        raise ValueError(f"{path}: required keys are 'schema' and 'agents'")

    schema = raw["schema"]
    if not isinstance(schema, int) or isinstance(schema, bool):
        raise ValueError(f"{path}: schema must be an integer")
    if schema != SCHEMA:
        raise ValueError(f"{path}: unsupported schema {schema}; expected {SCHEMA}")

    agents_raw = raw["agents"]
    if not _is_str_object(agents_raw):
        raise ValueError(f"{path}: agents must be a JSON object")

    agents: dict[str, list[str]] = {}
    for rel, digests_raw in agents_raw.items():
        if not rel:
            raise ValueError(f"{path}: agent paths must be non-empty strings")
        digests = _parse_digest_list(digests_raw, path=path, rel=rel)
        agents[rel] = digests

    if list(agents) != sorted(agents):
        raise ValueError(f"{path}: agent paths must be bytewise-sorted")

    return {"schema": schema, "agents": agents}


def _parse_digest_list(raw: object, *, path: Path, rel: str) -> list[str]:
    if not _is_object_list(raw):
        raise ValueError(f"{path}: digests for {rel} must be a list")
    digests: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            raise ValueError(f"{path}: digests for {rel} must be strings")
        if (
            len(item) != _DIGEST_LEN
            or item != item.lower()
            or any(c not in "0123456789abcdef" for c in item)
        ):
            raise ValueError(
                f"{path}: digest for {rel} must be lowercase 64-char sha256: {item!r}"
            )
        if item in seen:
            raise ValueError(f"{path}: duplicate digest for {rel}: {item}")
        seen.add(item)
        digests.append(item)
    if digests != sorted(digests):
        raise ValueError(f"{path}: digests for {rel} must be sorted")
    return digests


def _is_str_object(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def _is_object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


if __name__ == "__main__":
    sys.exit(main())
