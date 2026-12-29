"""Guard the folder a build replaces, and swap the finished build into it."""

from __future__ import annotations

import glob
import os
import shutil
import tempfile
from pathlib import Path

from marketplace_layout import BUILD_MARKER, ROOT


def check_target(target: Path, *, source_root: Path = ROOT) -> None:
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


def apply_umask_mode(directory: Path) -> None:
    """Give a ``mkdtemp`` directory (mode 0700) the permissions ``mkdir`` would."""
    umask = os.umask(0)
    _ = os.umask(umask)
    directory.chmod(0o777 & ~umask)


def sweep_stale_siblings(target: Path) -> None:
    """Remove staging and old directories a killed build left beside *target*."""
    name = glob.escape(target.name)
    for kind in ("staging", "old"):
        for stale in target.parent.glob(f".{name}.{kind}-*"):
            if stale.is_dir() and not stale.is_symlink():
                shutil.rmtree(stale, ignore_errors=True)


def swap_into_place(staging: Path, target: Path) -> None:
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


def _configured_homes() -> set[Path]:
    """Home directories this process must refuse to replace.

    ``Path.home`` follows ``USERPROFILE`` on Windows and ignores ``HOME``.
    A caller can set either variable to a directory that must not be replaced.
    """
    homes = {Path.home().resolve(strict=False)}
    for key in ("HOME", "USERPROFILE"):
        raw = os.environ.get(key)
        if raw:
            homes.add(Path(raw).resolve(strict=False))
    return homes


def _is_dangerous_target(path: Path, *, source_root: Path = ROOT) -> bool:
    root = source_root.resolve()
    dist = (source_root / "dist").resolve()
    return path in {Path(path.anchor), root, dist, *_configured_homes()}


def _is_under(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
    except ValueError:
        return False
    return True
