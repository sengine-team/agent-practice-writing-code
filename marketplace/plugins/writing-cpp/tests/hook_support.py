"""Setup shared by the hook tests: repos, the opt-in marker and the toolchain skip."""

from __future__ import annotations

import os
import shlex
import stat
import subprocess
from typing import TYPE_CHECKING, Final

from conftest import (
    PLUGIN_DIR,
    configure,
    copy_fixture,
    requires_tools,
    tool_skip_reason,
)

if TYPE_CHECKING:
    from pathlib import Path

HOOKS_COMMON: Final = PLUGIN_DIR / "hooks" / "common"
POST_EDIT: Final = HOOKS_COMMON / "post_edit.sh"
COARSE_CHECK: Final = HOOKS_COMMON / "coarse_check.sh"
LEDGER: Final = HOOKS_COMMON / "cpp_touch_ledger.py"
MARKER_NAME: Final = "writing-cpp-gate.local"

# Every tool the post-edit hook and the resolver call. A test that needs them all skips, with
# the reason, when any one of them fails `--version`.
HOOK_TOOLS: Final = (
    "cmake",
    "ninja",
    "clang++",
    "clang-tidy",
    "run-clang-tidy",
    "clang-format",
)
requires_hook_toolchain: Final = requires_tools(*HOOK_TOOLS)
# Tests that only need a configured repo when the tools exist configure it only then.
TOOLCHAIN_AVAILABLE: Final = all(tool_skip_reason(tool) is None for tool in HOOK_TOOLS)


def git_init(repo: Path) -> None:
    """Make *repo* a git repository with everything in it committed."""
    _ = subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    _ = subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    _ = subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "i"],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def opt_in(repo: Path) -> None:
    """Write the untracked opt-in marker."""
    marker = repo / ".claude" / MARKER_NAME
    marker.parent.mkdir(parents=True, exist_ok=True)
    _ = marker.write_text("", encoding="utf-8")


def make_repo(
    tmp_path: Path,
    fixture: str,
    *,
    opted_in: bool = True,
    configured: bool = False,
) -> Path:
    """Copy fixture *fixture* to a fresh git repo; optionally opt in and configure it."""
    repo = copy_fixture(fixture, tmp_path)
    if configured:
        done = configure(repo)
        assert done.returncode == 0, done.stdout + done.stderr
    git_init(repo)
    if opted_in:
        opt_in(repo)
    return repo


def make_executable(path: Path, text: str) -> Path:
    """Write *text* to *path* as an executable script."""
    _ = path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def logging_shims(tmp_path: Path, names: tuple[str, ...], real: dict[str, str]) -> Path:
    """A bin dir whose *names* append each call to ``calls.log`` then run the real tool."""
    bin_dir = tmp_path / "shims"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    for name in names:
        _ = make_executable(
            bin_dir / name,
            f'#!/bin/sh\necho "{name} $*" >> {shlex.quote(str(log))}\n'
            f'exec {shlex.quote(real[name])} "$@"\n',
        )
    return bin_dir


def path_with(bin_dir: Path) -> str:
    """The current PATH with *bin_dir* first."""
    return f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
