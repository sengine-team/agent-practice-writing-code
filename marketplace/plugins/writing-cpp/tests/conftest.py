"""Shared paths, fixtures, and helpers for the writing-cpp test suite."""

from __future__ import annotations

import functools
import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping

TESTS_DIR: Final = Path(__file__).resolve().parent
PLUGIN_DIR: Final = TESTS_DIR.parent
SKILL_DIR: Final = PLUGIN_DIR / "skills" / "writing-cpp"
FIXTURES_DIR: Final = TESTS_DIR / "fixtures"
GATE: Final = SKILL_DIR / "resolve_gate.sh"
STRICT_TIDY: Final = SKILL_DIR / "strict-tidy.yaml"
EXAMPLE_CLANG_FORMAT: Final = SKILL_DIR / "example.clang-format"

# cmake and ninja write build trees that both the host and containers may read. A private
# umask in the child would leave files other uids cannot open, so every build runs with a
# group-readable umask.
SHARED_TREE_UMASK: Final = 0o002
_VERSION_TIMEOUT: Final = 20.0
MISSING_TOOL_PREFIX: Final = "missing tool: "
_PROBE_FLAG: Final = {"run-clang-tidy": "--help"}


@functools.cache
def _skip_reason_on_path(tool: str, path: str) -> str | None:
    return tool_skip_reason(tool, {**os.environ, "PATH": path})


def tool_skip_reason(tool: str, env: Mapping[str, str] | None = None) -> str | None:
    """Why *tool* cannot be used, or None when ``<tool> --version`` succeeds.

    A tool counts as present only when it runs. A tool such as clang-format or cargo may be a
    mise shim that exists on PATH and still fails, so a PATH lookup alone would let a test run
    against a tool that cannot work. run-clang-tidy has no ``--version`` (it exits 2), so it
    is probed with ``--help`` instead.
    """
    flag = _PROBE_FLAG.get(tool, "--version")
    try:
        done = subprocess.run(
            [tool, flag],
            capture_output=True,
            text=True,
            check=False,
            timeout=_VERSION_TIMEOUT,
            env=None if env is None else dict(env),
        )
    except (OSError, subprocess.SubprocessError) as error:
        return f"`{tool} {flag}` could not start: {error}"
    if done.returncode != 0:
        return f"`{tool} {flag}` exited {done.returncode}"
    return None


def requires_tools(*tools: str) -> pytest.MarkDecorator:
    """Skip the test, with the reason, unless every tool in *tools* runs ``--version``."""
    reasons = [
        reason
        for tool in tools
        if (reason := _skip_reason_on_path(tool, os.environ.get("PATH", "")))
        is not None
    ]
    return pytest.mark.skipif(
        bool(reasons),
        reason=MISSING_TOOL_PREFIX
        + "; ".join(reasons)
        + " (install cmake, ninja and LLVM clang tools; mise.toml does not pin them)",
    )


CPP_TOOLS: Final = ("cmake", "ninja", "clang++", "clang-tidy", "clang-format", "ctest")
requires_cpp_toolchain: Final = requires_tools(*CPP_TOOLS)


def copy_fixture(name: str, tmp_path: Path) -> Path:
    """Copy fixture *name* into *tmp_path* so nothing ever builds in the source tree."""
    target = tmp_path / name
    _ = shutil.copytree(FIXTURES_DIR / name, target)
    return target


def configure(project: Path, build: str = "build") -> subprocess.CompletedProcess[str]:
    """Configure *project* with clang++ so a compile_commands.json exists for tidy."""
    return subprocess.run(
        [
            "cmake",
            "-S",
            ".",
            "-B",
            build,
            "-G",
            "Ninja",
            "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
            "-DCMAKE_CXX_COMPILER=clang++",
        ],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
        umask=SHARED_TREE_UMASK,
    )


def run_gate(
    *args: str, env: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run resolve_gate.sh with *args*; the umask covers anything --full builds."""
    return subprocess.run(
        ["bash", str(GATE), *args],
        capture_output=True,
        text=True,
        check=False,
        env=None if env is None else dict(env),
        umask=SHARED_TREE_UMASK,
    )


def parsed(out: str) -> dict[str, list[str]]:
    """Group ``key: value`` lines by key, keeping the order of repeats."""
    found: dict[str, list[str]] = {}
    for line in out.splitlines():
        key, sep, value = line.partition(": ")
        if sep and key and " " not in key:
            found.setdefault(key, []).append(value)
    return found


def config_fields(out: str) -> dict[str, str]:
    """The ``config:`` line split into its ``name=value`` fields."""
    line = parsed(out)["config"][0]
    return dict(field.split("=", 1) for field in line.split())


def env_with_path(path: str) -> dict[str, str]:
    """The current environment with PATH replaced."""
    env = {key: value for key, value in os.environ.items() if key != "PATH"}
    env["PATH"] = path
    return env


@pytest.fixture(scope="session")
def doc_scratch(tmp_path_factory: pytest.TempPathFactory) -> Callable[[str], Path]:
    """Return a factory giving each document stem its own scratch directory.

    Documents never share a directory, so one document's compile_commands.json never mixes
    with another's. The same stem returns the same directory for the whole session. The
    directory is made group-readable because mktemp-style creation uses mode 0700.
    """
    made: dict[str, Path] = {}

    def scratch_for(stem: str) -> Path:
        if stem not in made:
            directory = tmp_path_factory.mktemp(stem)
            directory.chmod(0o775)
            made[stem] = directory
        return made[stem]

    return scratch_for


# `just test` sets AGENT_PLUGINS_TEST_TOOLS=1 (scripts/test_tools.bash). Under it, a test
# that skips because an external tool is missing must fail, or the suite can pass without
# ever running the gate. A skip counts only when its reason starts with
# MISSING_TOOL_PREFIX.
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
