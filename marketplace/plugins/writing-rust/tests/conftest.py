"""Shared paths, fixtures, and helpers for the writing-rust test suite."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest

if TYPE_CHECKING:
    from collections.abc import Sequence

TESTS_DIR: Final = Path(__file__).resolve().parent
PLUGIN_DIR: Final = TESTS_DIR.parent
SKILL_DIR: Final = PLUGIN_DIR / "skills" / "writing-rust"
FIXTURES_DIR: Final = TESTS_DIR / "fixtures"
STRICT_LINTS: Final = SKILL_DIR / "strict-lints.toml"

PINNED_TOOLCHAIN: Final = "1.98.0"
MSRV_TOOLCHAIN: Final = "1.74.0"

requires_cargo = pytest.mark.skipif(
    shutil.which("cargo") is None,
    reason="no cargo on PATH; install rustup to run the Rust gate tests",
)


# Keep Cargo fixture outputs accessible to the shared group when tests run
# under different users on the host and in a container.
_SHARED_TREE_UMASK: Final = 0o002


def rustup_for_toolchain(
    toolchain: str, candidates: Sequence[str | None] | None = None
) -> str | None:
    """Return a rustup binary that can run *toolchain* without fetching it."""
    paths = candidates
    if paths is None:
        paths = [shutil.which("rustup"), str(Path.home() / ".cargo/bin/rustup")]
    for candidate in dict.fromkeys(paths):
        if candidate is None or not Path(candidate).is_file():
            continue
        result = subprocess.run(
            [candidate, "run", toolchain, "cargo", "--version"],
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "RUSTUP_AUTO_INSTALL": "0"},
        )
        if result.returncode == 0:
            return candidate
    return None


def run_cargo(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run ``cargo`` with *args* and return the completed process.

    The umask is set in the child rather than this process, so it applies to
    everything cargo writes without disturbing the test session's own.
    """
    command = ["cargo", *args]
    env: dict[str, str] | None = None
    if args and args[0].startswith("+"):
        toolchain = args[0][1:]
        rustup = rustup_for_toolchain(toolchain)
        if rustup is not None:
            command = [rustup, "run", toolchain, "cargo", *args[1:]]
            env = {**os.environ, "RUSTUP_AUTO_INSTALL": "0"}

    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        cwd=cwd,
        check=False,
        umask=_SHARED_TREE_UMASK,
        env=env,
    )


def clippy_pedantic(*extra: str) -> Sequence[str]:
    """Return the clippy argument list, pedantic before deny, never reversed."""
    return ("clippy", *extra, "--", "-W", "clippy::pedantic", "-D", "warnings")


@pytest.fixture(scope="session")
def example_workspace(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One cargo workspace with a shared target dir for every doc example."""
    root = tmp_path_factory.mktemp("doc-examples")
    (root / "Cargo.toml").write_text(
        '[workspace]\nresolver = "3"\nmembers = ["crates/*"]\n',
        encoding="utf-8",
    )
    (root / "crates").mkdir()
    return root
