"""The C++ half of resolve_gate.sh: project rules, the tidy plan, and the --run and --full modes.

usage: cpp_gate.py cpp-file --root <dir> --skill-dir <dir> -- file
       cpp_gate.py print --root <dir> --skill-dir <dir> [--discovery-status N] < discovery
       cpp_gate.py full  --root <dir> --skill-dir <dir> [--discovery-status N] < discovery
       cpp_gate.py run   --root <dir> --skill-dir <dir> [-- file...]

gate_discovery.py walks the shared ladder and its output arrives on stdin. This module adds what
only C++ needs: which .clang-tidy governs each file, the shipped baseline for files with none,
the owner's [[overrides]] table, the declared standard and exception policy, and the notes that
say when a project's own rule makes the gate weak. It never edits a project file.

Exit codes: 0 clean, 1 a check failed, 2 the check could not run (a missing tool, no compile
database, an invalid [[overrides]] table).
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_discovery as gd
from cpp_checks import run_checks, run_post_lint_checks
from cpp_database_search import find_database
from cpp_files import HEADER_SUFFIXES, SOURCE_SUFFIXES, is_cpp_header
from cpp_project import EncodingError, GateError
from cpp_report import build_report
from cpp_resolve import Resolved, render, resolve
from cpp_run_tools import gate_tool_problem, relative_name, require, say

if TYPE_CHECKING:
    from collections.abc import Sequence

    from cpp_model import Report


def _needed_tools(steps: Sequence[tuple[str, str]], resolved: Resolved) -> list[str]:
    needed: list[str] = []
    for role, line in steps:
        for segment in line.split("&&"):
            try:
                words = shlex.split(segment)
            except ValueError as error:
                raise GateError(
                    f"the {role} line cannot be split ({error}): {line}"
                ) from error
            if words:
                needed.append(words[0])
    if resolved.generic:
        needed += ["ninja", "clang++", "clang-tidy"]
    return needed


def full_gate(report: Report, resolved: Resolved) -> int:
    """Run the resolved format, lint and test lines, in that order, stopping at the first failure."""
    if "lint" not in resolved.commands or "test" not in resolved.commands:
        raise GateError("no gate commands were resolved; see the print-mode ask: line")
    say(render(report, resolved))
    steps = [
        (role, resolved.commands[role])
        for role in ("format", "lint", "test")
        if role in resolved.commands
    ]
    tools = sorted(set(_needed_tools(steps, resolved)))
    require(
        (gate_tool_problem(report.root, tool) for tool in tools),
        prefix="cannot run the gate: ",
    )
    for role, line in steps:
        if _run_step(report.root, role, line) != 0:
            return 1
        if role == "lint" and run_post_lint_checks(report) != 0:
            return 1
    return 0


def _run_step(root: Path, role: str, line: str) -> int:
    done = subprocess.run(["bash", "-c", line], cwd=root, check=False)
    if done.returncode in (126, 127):
        raise GateError(f"the {role} step could not start: {line}")
    if done.returncode != 0:
        print(
            f"resolve_gate.sh: the {role} step failed (exit {done.returncode}): {line}",
            file=sys.stderr,
        )
    return done.returncode


def cpp_file(root: Path, name: str) -> int:
    """Exit 0 and say why when *name* counts as C++, exit 1 when it does not."""
    rel = relative_name(root, name)
    suffix = Path(rel).suffix
    if suffix in SOURCE_SUFFIXES or suffix in HEADER_SUFFIXES:
        say("cpp: yes")
        return 0
    if suffix == ".h" and is_cpp_header(root, find_database(root), rel):
        say("cpp: yes")
        return 0
    say("cpp: no")
    return 1


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="cpp_gate.py")
    _ = parser.add_argument("mode", choices=["print", "run", "full", "cpp-file"])
    _ = parser.add_argument("--root", required=True)
    _ = parser.add_argument("--skill-dir", required=True)
    _ = parser.add_argument("--discovery-status", type=int, default=0)
    _ = parser.add_argument("files", nargs="*")
    args = parser.parse_args(argv)
    mode = str(args.mode)
    root = Path(str(args.root)).resolve()
    skill_dir = Path(str(args.skill_dir))
    files = [str(name) for name in args.files]
    try:
        if mode == "run":
            return run_checks(root, skill_dir, files)
        if mode == "cpp-file":
            if len(files) != 1:
                raise GateError("cpp-file mode takes exactly one file")
            return cpp_file(root, files[0])
        if files:
            raise GateError(f"{mode} mode takes no file arguments")
        report = build_report(root, skill_dir)
        resolved = resolve(report, sys.stdin.read(), int(args.discovery_status))
        if mode == "full":
            return full_gate(report, resolved)
        print(render(report, resolved))
        return 0
    except EncodingError as error:
        print(f"resolve_gate.sh: {error}", file=sys.stderr)
        return 1
    except (GateError, gd.ExplicitError) as error:
        print(f"resolve_gate.sh: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
