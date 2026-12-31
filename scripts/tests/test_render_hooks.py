"""`render_hooks.py --check` agrees with the repo and catches drift in a copy."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "render_hooks.py"
VICTIM = Path("marketplace/plugins/writing-python/hooks/common/opt_in.sh")


def _run_check(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(root / "scripts" / "render_hooks.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )


def _skip_files(directory: str, names: list[str]) -> list[str]:
    return [
        name
        for name in names
        if name in {"node_modules", "__pycache__"}
        or not (Path(directory) / name).is_dir()
    ]


@pytest.fixture(scope="module")
def _rendered_tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One known-fresh rendered tree copied cheaply by each test."""
    base = tmp_path_factory.mktemp("render-hooks")
    _ = shutil.copytree(
        REPO / "scripts",
        base / "scripts",
        ignore=shutil.ignore_patterns("__pycache__", "tests"),
    )
    _ = shutil.copytree(
        REPO / "marketplace" / "shared",
        base / "marketplace" / "shared",
    )
    # Directories only: render creates every file it needs, and an output
    # may sit anywhere under a plugin, not just under hooks/.
    _ = shutil.copytree(
        REPO / "marketplace" / "plugins",
        base / "marketplace" / "plugins",
        ignore=_skip_files,
    )
    # Start the copy from a known-fresh render, whatever the real tree holds.
    _ = subprocess.run(
        [sys.executable, str(base / "scripts" / "render_hooks.py")],
        check=True,
        capture_output=True,
    )
    return base


@pytest.fixture
def tree_copy(tmp_path: Path, _rendered_tree: Path) -> Path:
    """An isolated copy of just the files the generator reads or writes."""
    dest = tmp_path / "tree"
    _ = shutil.copytree(_rendered_tree, dest)
    return dest


def test_repo_rendered_files_match_a_fresh_render() -> None:
    result = _run_check(REPO)
    assert result.returncode == 0, result.stdout + result.stderr


def test_clean_copy_passes(tree_copy: Path) -> None:
    assert _run_check(tree_copy).returncode == 0


def _edit(root: Path) -> None:
    target = root / VICTIM
    text = target.read_text(encoding="utf-8")
    _ = target.write_text(text + "# drift\n", encoding="utf-8")


def _chmod(root: Path) -> None:
    (root / VICTIM).chmod(0o644)


def _delete(root: Path) -> None:
    (root / VICTIM).unlink()


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [(_edit, "content differs"), (_chmod, "mode is"), (_delete, "missing")],
)
def test_drift_is_reported_and_nothing_is_written(
    tree_copy: Path, mutate: Callable[[Path], None], expected: str
) -> None:
    mutate(tree_copy)
    target = tree_copy / VICTIM
    before = (target.read_bytes(), target.stat().st_mode) if target.exists() else None

    result = _run_check(tree_copy)

    assert result.returncode == 1
    assert f"{VICTIM}: " in result.stdout
    assert expected in result.stdout
    after = (target.read_bytes(), target.stat().st_mode) if target.exists() else None
    assert after == before


def test_orphaned_generated_file_is_reported(tree_copy: Path) -> None:
    orphan = tree_copy / "marketplace/plugins/writing-python/hooks/common/stale.sh"
    _ = orphan.write_text(
        "#!/bin/sh\n# GENERATED FILE. Do not edit.\necho hi\n", encoding="utf-8"
    )
    plain = tree_copy / "marketplace/plugins/writing-python/hooks/common/hand.sh"
    _ = plain.write_text("#!/bin/sh\necho hand-written\n", encoding="utf-8")

    result = _run_check(tree_copy)

    assert result.returncode == 1
    assert "hooks/common/stale.sh: orphaned generated file" in result.stdout
    assert "hand.sh" not in result.stdout
