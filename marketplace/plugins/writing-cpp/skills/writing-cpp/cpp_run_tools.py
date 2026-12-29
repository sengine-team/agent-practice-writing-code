"""Helpers for running the C++ gate's tools and saying what happened."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Final

from cpp_project import GateError

if TYPE_CHECKING:
    from collections.abc import Iterable

VERSION_TIMEOUT: Final = 20.0
# The tools the gate lines run, with the flag that proves each one can start. A mise shim can
# sit on PATH and still fail, so being on PATH is not enough. run-clang-tidy has no --version.
_PROBED_TOOLS: Final = {
    "clang-format": "--version",
    "clang-tidy": "--version",
    "run-clang-tidy": "--help",
    "cmake": "--version",
    "ctest": "--version",
    "ninja": "--version",
    "clang++": "--version",
}


def tool_problem(tool: str, flag: str = "--version") -> str | None:
    """Why *tool* cannot run, or None. A tool on PATH that fails `--version` cannot run."""
    if shutil.which(tool) is None:
        return f"{tool} is not on PATH"
    try:
        done = subprocess.run(
            [tool, flag], capture_output=True, check=False, timeout=VERSION_TIMEOUT
        )
    except (OSError, subprocess.SubprocessError) as error:
        return f"{tool} {flag} could not start: {error}"
    return None if done.returncode == 0 else f"{tool} {flag} exited {done.returncode}"


def gate_tool_problem(root: Path, tool: str) -> str | None:
    """Why *tool* cannot run. A known C++ tool must also pass its probe, as in --run."""
    if "/" in tool:
        return None if os.access(root / tool, os.X_OK) else f"{tool} not found"
    flag = _PROBED_TOOLS.get(tool)
    if flag is not None:
        return tool_problem(tool, flag)
    return None if shutil.which(tool) is not None else f"{tool} not found"


def require(problems: Iterable[str | None], prefix: str = "") -> None:
    """Stop the gate when any tool reported a problem."""
    found = [problem for problem in problems if problem]
    if found:
        raise GateError(prefix + "; ".join(found))


def relative_name(root: Path, name: str) -> str:
    path = Path(name)
    absolute = path if path.is_absolute() else Path.cwd() / path
    if not absolute.exists() and not path.is_absolute():
        absolute = root / path
    try:
        return absolute.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as error:
        raise GateError(f"{name} is outside {root}") from error


def say(*lines: str) -> None:
    for line in lines:
        print(line, flush=True)
