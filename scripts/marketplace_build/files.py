"""Copy plugin files into a staged tree, and digest what was staged."""

from __future__ import annotations

import hashlib
import shutil
import stat
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

PLUGIN_ROOT_RESOURCES: tuple[str, ...] = ("review-policy.json",)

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


def copy_tree(
    source: Path,
    dest: Path,
    *,
    ignored_files: frozenset[Path] | None = None,
) -> None:
    if not source.is_dir():
        return
    resolved = source.resolve()
    ignored = (
        ignored_files if ignored_files is not None else git_ignored_files(resolved)
    )
    shutil.copytree(source, dest, ignore=_copy_ignore(ignored))
    # Read-only release caches preserve mode bits through copytree; staged
    # marketplace trees must stay writable for follow-on manifests and edits.
    _ensure_tree_owner_writable(dest)


def copy_plugin_root_resources(plugin_dir: Path, plugin_root: Path) -> None:
    for name in PLUGIN_ROOT_RESOURCES:
        source = plugin_dir / name
        if source.is_file():
            dest = plugin_root / name
            shutil.copy2(source, dest)
            _ensure_owner_writable(dest)


def content_token(staged: Path, extra: Sequence[Path] = ()) -> str:
    """Digest of the staged plugin payload, stable across rebuilds of the same content.

    This token must change when the plugin's content changes and stay identical when it
    does not. It used to be a timestamp plus ``time.time_ns()``, which produced a new
    version on every build even from byte-identical source. Each host then installed the
    plugin into a new version-stamped directory and deleted the old one, so any session
    already open still resolved hook commands against the removed directory and every
    hook died with exit 127 until the session was restarted.
    """
    files = sorted(p for p in staged.rglob("*") if p.is_file())
    entries = [(p.relative_to(staged).as_posix().encode(), p) for p in files]
    # Source files that are rewritten into the staged tree after the token is taken.
    entries += [(b"source:" + path.name.encode(), path) for path in extra]
    digest = hashlib.sha256()
    for label, path in entries:
        digest.update(label + b"\0")
        with path.open("rb") as handle:
            _ = hashlib.file_digest(handle, lambda: digest)
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def _copy_ignore(
    ignored_files: frozenset[Path],
) -> Callable[[str, list[str]], set[str]]:
    by_name = shutil.ignore_patterns(*IGNORED_NAMES)

    def ignore(directory: str, names: list[str]) -> set[str]:
        skipped = set(by_name(directory, names))
        if ignored_files:
            skipped.update(
                name for name in names if Path(directory, name) in ignored_files
            )
        return skipped

    return ignore


def git_ignored_files(source: Path) -> frozenset[Path]:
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


def _ensure_tree_owner_writable(root: Path) -> None:
    """Grant owner write on every non-symlink path under *root* (and *root*)."""
    if not root.exists():
        return
    _ensure_owner_writable(root)
    for path in root.rglob("*"):
        _ensure_owner_writable(path)


def _ensure_owner_writable(path: Path) -> None:
    if not path.is_symlink():
        mode = stat.S_IMODE(path.lstat().st_mode)
        if not (mode & stat.S_IWUSR):
            path.chmod(mode | stat.S_IWUSR)
