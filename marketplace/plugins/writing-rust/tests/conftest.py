"""Shared paths, fixtures, and helpers for the writing-rust test suite."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

TESTS_DIR: Final = Path(__file__).resolve().parent
PLUGIN_DIR: Final = TESTS_DIR.parent
SKILL_DIR: Final = PLUGIN_DIR / "skills" / "writing-rust"
FIXTURES_DIR: Final = TESTS_DIR / "fixtures"
STRICT_LINTS: Final = SKILL_DIR / "strict-lints.toml"

PINNED_TOOLCHAIN: Final = "1.100.1"
MSRV_TOOLCHAIN: Final = "1.74.0"

requires_cargo = pytest.mark.skipif(
    shutil.which("cargo") is None,
    reason="missing tool: cargo is not on PATH (mise.toml pins rust; run `just setup`)",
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


# `just test` sets AGENT_PLUGINS_TEST_TOOLS=1 (scripts/test_tools.bash). Under it, a test
# that skips because an external tool is missing must fail, or the suite can pass without
# ever running the gate. A skip counts only when its reason starts with this prefix.
MISSING_TOOL_PREFIX: Final = "missing tool: "
_REQUIRE_TOOLS_ENV: Final = "AGENT_PLUGINS_TEST_TOOLS"


def _skip_reason(report: pytest.TestReport) -> str:
    longrepr = report.longrepr
    if not isinstance(longrepr, tuple):
        return ""
    return str(longrepr[2]).removeprefix("Skipped: ")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Turn a missing-tool skip into a failure when the tools are required."""
    report = yield
    if os.environ.get(_REQUIRE_TOOLS_ENV) != "1" or not report.skipped:
        return report
    reason = _skip_reason(report)
    if reason.startswith(MISSING_TOOL_PREFIX):
        report.outcome = "failed"
        report.longrepr = (
            f"{item.nodeid}: {reason}\n"
            f"{_REQUIRE_TOOLS_ENV}=1 (set by `just test`) forbids skipping a test "
            "for a missing tool. Install it and rerun. mise.toml pins only the "
            "shell tools, Node, pnpm, ruff and Rust (run `just setup`); install any other tool "
            "with its own installer or your system package manager."
        )
    return report
