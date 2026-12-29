"""The --run checks: format, suppressions, tidy and AST rules, without a build."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING

from cpp_ast import AstTarget, run_ast_checks
from cpp_commands import format_argv, format_groups
from cpp_database_search import find_database
from cpp_report import build_report, config_line, exception_policy
from cpp_run_tools import VERSION_TIMEOUT, relative_name, require, say, tool_problem
from cpp_tidy import run_tidy

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from cpp_model import Report


def run_checks(root: Path, skill_dir: Path, names: Sequence[str]) -> int:
    """Format, suppressions, tidy, and AST checks: never configure, build or run tests."""
    files = [relative_name(root, name) for name in names] if names else None
    report = build_report(root, skill_dir, files)
    if report.not_cpp and _only_other_headers(report):
        return 0
    problems = [tool_problem("clang-tidy"), tool_problem("run-clang-tidy", "--help")]
    if report.format_file:
        problems.append(tool_problem("clang-format"))
    require(problems)
    say(config_line(report, "run"), *(f"note: {note}" for note in report.notes))
    targets = list(dict.fromkeys([*report.units, *report.headers]))
    only = targets if names else None
    status = _check_format(report, targets)
    supp_status = _run_suppressions(root, skill_dir, only_files=only)
    tidy_status, could_not = run_tidy(report, named=bool(names))
    ast_status = _run_ast(report, only_files=only)
    combined = max(status, supp_status, tidy_status, ast_status)
    reasons = list(report.unchecked)
    if could_not is not None and (report.units or not report.unchecked):
        reasons.append(could_not)
    if reasons:
        return _give_up(combined, "; ".join(reasons))
    return combined


def _only_other_headers(report: Report) -> bool:
    """Note each .h file that is not C++; true when nothing else was named."""
    say(
        *(
            f"note: {rel} is a .h file with no C++ database entry and no .cpp, .cc or "
            ".cxx beside it, so it is not checked as C++"
            for rel in report.not_cpp
        )
    )
    return not report.units and not report.headers


def run_post_lint_checks(report: Report) -> int:
    if _run_suppressions(report.root, report.skill_dir, only_files=None) != 0:
        return 1
    if report.database is None:
        report.database = find_database(report.root)
    return _run_ast(report, only_files=None)


def _check_format(report: Report, targets: Sequence[str]) -> int:
    if not report.format_file or not targets:
        return 0
    status = 0
    for style, group in format_groups(report, targets):
        done = subprocess.run(format_argv(style, group), cwd=report.root, check=False)
        if done.returncode != 0:
            status = 1
    return status


def _has_git_head(root: Path) -> bool:
    if shutil.which("git") is None:
        return False
    done = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", "HEAD^{commit}"],
        capture_output=True,
        check=False,
        timeout=VERSION_TIMEOUT,
    )
    return done.returncode == 0


def _run_suppressions(
    root: Path, skill_dir: Path, *, only_files: Sequence[str] | None
) -> int:
    """Run check_suppressions.sh, scoped to --changed-since HEAD when in git."""
    script = skill_dir / "check_suppressions.sh"
    if not script.is_file():
        return 0
    has_head = _has_git_head(root)
    if not has_head and only_files is None:
        say("note: check_suppressions.sh skipped (no git HEAD to scope changed lines)")
        return 0
    changed = ["--changed-since", "HEAD"] if has_head else []
    argv = ["bash", str(script), *changed, "."]
    done = subprocess.run(argv, cwd=root, capture_output=True, text=True, check=False)
    if done.returncode == 2:
        detail = [*done.stderr.strip().splitlines(), "exit 2"][0]
        say(f"note: check_suppressions.sh could not run ({detail})")
    if done.returncode != 1:
        return 0
    lines = _lines_about(done.stdout, only_files)
    say(*lines)
    return 1 if lines else 0


def _lines_about(output: str, only_files: Sequence[str] | None) -> list[str]:
    """Keep the path:line: messages about the given files, or all of them."""
    lines = output.splitlines()
    if only_files is None:
        return lines
    allowed = set(only_files)
    return [
        line for line in lines if line.rpartition(": ")[0].rpartition(":")[0] in allowed
    ]


def _run_ast(report: Report, *, only_files: Sequence[str] | None) -> int:
    """Run the 9-rule clang-query AST pack when a usable compile database exists."""
    database = report.database
    if database is None or database.gcc_only() or not report.units:
        return 0
    spelled = database.lookup()
    paths = [
        found
        for rel in report.units
        if (found := spelled.get(os.path.realpath(report.root / rel))) is not None
    ]
    if not paths:
        return 0
    status, findings, note = run_ast_checks(
        AstTarget(
            root=report.root,
            skill_dir=report.skill_dir,
            build_dir=str(database.directory),
            units=paths,
            only_files=only_files,
            skip_extern_c=exception_policy(report) == "forbidden",
        )
    )
    if findings:
        say(*findings)
    if note:
        say(f"note: {note}")
    return status


def _give_up(status: int, reason: str) -> int:
    print(f"resolve_gate.sh: {reason}", file=sys.stderr)
    say(f"note: {reason}")
    return 1 if status == 1 else 2
