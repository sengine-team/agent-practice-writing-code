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
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_discovery as gd
from cpp_ast import AstTarget, run_ast_checks
from cpp_commands import (
    file_regex,
    format_argv,
    format_command,
    format_groups,
    generic_configure,
    runnable,
    suppressions_command,
    tidy_argv,
    tidy_steps,
)
from cpp_database_search import find_database
from cpp_files import HEADER_SUFFIXES, SOURCE_SUFFIXES, is_cpp_header
from cpp_notes import gcc_note
from cpp_project import (
    CI_NOTE,
    DEFAULTS_NOTE,
    GENERIC_BUILD,
    GENERIC_BUILD_STEP,
    GENERIC_TEST,
    GateError,
    regex_escape,
)
from cpp_report import build_report, config_line, exception_policy
from cpp_tidy_config import read_tidy_config

if TYPE_CHECKING:
    from collections.abc import Sequence

    from cpp_model import Report
_VERSION_TIMEOUT: Final = 20.0
# The tools the gate lines run, with the flag that proves each one can start. A mise shim can
# sit on PATH and still fail, so being on PATH is not enough. run-clang-tidy has no --version.
PROBED_TOOLS: Final = {
    "clang-format": "--version",
    "clang-tidy": "--version",
    "run-clang-tidy": "--help",
    "cmake": "--version",
    "ctest": "--version",
    "ninja": "--version",
    "clang++": "--version",
}


# --- print mode ---------------------------------------------------------------------------------


@dataclass
class Resolved:
    source: str
    commands: dict[str, str]
    notes: list[str]
    candidates: list[str]
    ask: str
    generic: bool


def _parse_discovery(
    text: str,
) -> tuple[str, dict[str, str], list[str], list[str], str]:
    source, ask = "none", ""
    commands: dict[str, str] = {}
    notes: list[str] = []
    candidates: list[str] = []
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        value = value.strip()
        if not sep:
            continue
        if key == "source":
            source = value
        elif key in ("format", "lint", "test"):
            commands[key] = value
        elif key == "note":
            notes.append(value)
        elif key == "candidate":
            candidates.append(value)
        elif key == "ask":
            ask = value
    return source, commands, notes, candidates, ask


def _ci_files(root: Path) -> list[str]:
    workflows = root / ".github" / "workflows"
    found = sorted(workflows.glob("*.y*ml")) if workflows.is_dir() else []
    found += [root / rel for rel in gd.CI_FILES if (root / rel).is_file()]
    return [path.relative_to(root).as_posix() for path in found]


def resolve(report: Report, discovery: str, status: int) -> Resolved:
    source, commands, notes, candidates, ask = _parse_discovery(
        discovery if status == 0 else ""
    )
    if status != 0:
        notes.append(
            "gate discovery could not run (python3 3.11+ and gate_discovery.py are needed)"
        )
    root = report.root
    preset_names = gd.gate_preset_names(root, "cpp") if source == "explicit" else None
    generic = False
    if source == "cmake-preset" or preset_names is not None:
        plan = gd.preset_plan(root, preset_names or ("gate", "gate", "gate"))
        if isinstance(plan, str):
            raise GateError(plan)
        commands["lint"] = plan.lint(tidy_steps(report, plan.binary_dir))
        fmt = format_command(report)
        if fmt is not None:
            _ = commands.setdefault("format", fmt)
    elif source == "none" and not ask:
        generic = True
        source = "cmake"
        fmt = format_command(report)
        if fmt is not None:
            commands["format"] = fmt
        commands["lint"] = " && ".join(
            [
                generic_configure(),
                GENERIC_BUILD_STEP,
                *tidy_steps(report, GENERIC_BUILD),
            ]
        )
        commands["test"] = GENERIC_TEST
        if not (root / "CMakeLists.txt").is_file():
            notes.append(
                "no CMakeLists.txt at the root; these defaults assume a CMake project"
            )
    ci = _ci_files(root)
    candidates += [
        f"ci: {rel}"
        for rel in ci
        if not any(f"ci: {rel}:" in entry for entry in candidates)
    ]
    notes += report.notes
    if ci:
        notes.append(CI_NOTE)
    if generic:
        notes.append(DEFAULTS_NOTE)
    return Resolved(source, commands, notes, candidates, ask, generic)


def render(report: Report, resolved: Resolved) -> str:
    out = [f"source: {resolved.source}"]
    out += [
        f"{role}: {resolved.commands[role]}"
        for role in ("format", "lint", "test")
        if role in resolved.commands
    ]
    if not resolved.ask and "lint" in resolved.commands:
        out.append(f"suppressions: {suppressions_command(report.skill_dir)}")
    out.append(config_line(report, resolved.source))
    seen: set[str] = set()
    for note in resolved.notes:
        if note not in seen:
            seen.add(note)
            out.append(f"note: {note}")
    out += [f"candidate: {entry}" for entry in resolved.candidates]
    if resolved.ask:
        out.append(f"ask: {resolved.ask}")
    return "\n".join(out)


# --- --run and --full ---------------------------------------------------------------------------


def tool_problem(tool: str, flag: str = "--version") -> str | None:
    """Why *tool* cannot run, or None. A tool on PATH that fails `--version` cannot run."""
    if shutil.which(tool) is None:
        return f"{tool} is not on PATH"
    try:
        done = subprocess.run(
            [tool, flag], capture_output=True, check=False, timeout=_VERSION_TIMEOUT
        )
    except (OSError, subprocess.SubprocessError) as error:
        return f"{tool} {flag} could not start: {error}"
    return None if done.returncode == 0 else f"{tool} {flag} exited {done.returncode}"


def _relative(root: Path, name: str) -> str:
    path = Path(name)
    absolute = path if path.is_absolute() else Path.cwd() / path
    if not absolute.exists() and not path.is_absolute():
        absolute = root / path
    try:
        return absolute.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as error:
        raise GateError(f"{name} is outside {root}") from error


def _say(*lines: str) -> None:
    for line in lines:
        print(line, flush=True)


def _check_format(report: Report, targets: Sequence[str]) -> int:
    if not report.format_file or not targets:
        return 0
    status = 0
    for style, group in format_groups(report, targets):
        done = subprocess.run(format_argv(style, group), cwd=report.root, check=False)
        if done.returncode != 0:
            status = 1
    return status


def _run_post_lint_checks(report: Report) -> int:
    if _run_suppressions(report.root, report.skill_dir, only_files=None) != 0:
        return 1
    if report.database is None:
        report.database = find_database(report.root)
    return _run_ast(report, only_files=None)


def run_checks(root: Path, skill_dir: Path, names: Sequence[str]) -> int:
    """Format, suppressions, tidy, and AST checks: never configure, build or run tests."""
    files = [_relative(root, name) for name in names] if names else None
    report = build_report(root, skill_dir, files)
    if report.not_cpp:
        _say(
            *(
                f"note: {rel} is a .h file with no C++ database entry and no .cpp, .cc or "
                ".cxx beside it, so it is not checked as C++"
                for rel in report.not_cpp
            )
        )
        if not report.units and not report.headers:
            return 0
    problems = [
        p
        for p in (tool_problem("clang-tidy"), tool_problem("run-clang-tidy", "--help"))
        if p
    ]
    if report.format_file:
        problems += [p for p in (tool_problem("clang-format"),) if p]
    if problems:
        raise GateError("; ".join(problems))
    _say(config_line(report, "run"), *(f"note: {note}" for note in report.notes))
    targets = list(dict.fromkeys([*report.units, *report.headers]))
    only = targets if names else None
    status = _check_format(report, targets)
    supp_status = _run_suppressions(root, skill_dir, only_files=only)
    tidy_status, could_not = _tidy(report, named=bool(names))
    ast_status = _run_ast(report, only_files=only)
    combined = max(status, supp_status, tidy_status, ast_status)
    reasons = list(report.unchecked)
    if could_not is not None and (report.units or not report.unchecked):
        reasons.append(could_not)
    if reasons:
        return _give_up(combined, "; ".join(reasons))
    return combined


def _has_git_head(root: Path) -> bool:
    if shutil.which("git") is None:
        return False
    done = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", "HEAD^{commit}"],
        capture_output=True,
        check=False,
        timeout=_VERSION_TIMEOUT,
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
        _say("note: check_suppressions.sh skipped (no git HEAD to scope changed lines)")
        return 0
    argv = ["bash", str(script)]
    if has_head:
        argv += ["--changed-since", "HEAD"]
    argv.append(".")
    done = subprocess.run(argv, cwd=root, capture_output=True, text=True, check=False)
    if done.returncode == 2:
        detail = done.stderr.strip().splitlines()[:1]
        msg = detail[0] if detail else "exit 2"
        _say(f"note: check_suppressions.sh could not run ({msg})")
        return 0
    if done.returncode != 1:
        return 0
    allowed = set(only_files) if only_files is not None else None
    lines = [
        line
        for line in done.stdout.splitlines()
        if allowed is None or line.rpartition(": ")[0].rpartition(":")[0] in allowed
    ]
    if lines:
        _say(*lines)
        return 1
    return 0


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
        _say(*findings)
    if note:
        _say(f"note: {note}")
    return status


def _give_up(status: int, reason: str) -> int:
    print(f"resolve_gate.sh: {reason}", file=sys.stderr)
    _say(f"note: {reason}")
    return 1 if status == 1 else 2


def _tidy(report: Report, *, named: bool) -> tuple[int, str | None]:
    """Run each tidy group: 1 when any group failed, and why tidy could not run at all.

    A named file missing from the database is a check that could not be made. In the sweep
    with no files named, a file the build does not compile is skipped with a note.
    """
    database = report.database
    if database is None:
        return (
            0,
            "no compile_commands.json, so tidy cannot run; configure the project first",
        )
    gcc = database.gcc_only()
    if gcc:
        return 0, gcc_note(database, gcc)
    if not report.units:
        return 0, "no C++ translation unit to tidy among the files given"
    status = 0
    spelled = database.lookup()
    if named:
        missing = [
            rel
            for group in report.groups
            if runnable(report, group)
            for rel in group.files
            if os.path.realpath(report.root / rel) not in spelled
        ]
        if missing:
            return 0, (
                f"{', '.join(missing)} not in {database.directory}/compile_commands.json, "
                "so tidy cannot check the named files; build them first"
            )
    prefix = report.root.resolve().as_posix()
    ran = False
    for group in report.groups:
        if not runnable(report, group):
            continue
        paths: list[str] = []
        for rel in group.files:
            found = spelled.get(os.path.realpath(report.root / rel))
            if found is None:
                _say(
                    f"note: {rel} is not in {database.directory}/compile_commands.json; skipped"
                )
            else:
                paths.append(found)
        if not paths:
            continue
        if all(path.startswith(prefix + "/") for path in paths):
            regex = file_regex(prefix, [path[len(prefix) + 1 :] for path in paths])
        else:
            regex = "^(" + "|".join(regex_escape(path) for path in sorted(paths)) + ")$"
        argv = tidy_argv(report, group, str(database.directory), regex)
        done = subprocess.run(
            argv, cwd=report.root, capture_output=True, text=True, check=False
        )
        sys.stdout.write(done.stdout)
        sys.stderr.write(done.stderr)
        ran = True
        status = 1 if done.returncode != 0 else status
        config = report.root / group.config
        if group.kind == "project" and not read_tidy_config(config).warnings_as_errors:
            count = len(re.findall(r": warning: ", done.stdout + done.stderr))
            plural = "" if count == 1 else "s"
            _say(f"note: weak-gate: {count} warning{plural} under {group.config}")
    if not ran:
        return status, "no file to tidy is in compile_commands.json"
    return status, None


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
    _say(render(report, resolved))
    steps = [
        (role, resolved.commands[role])
        for role in ("format", "lint", "test")
        if role in resolved.commands
    ]
    problems = [
        problem
        for tool in sorted(set(_needed_tools(steps, resolved)))
        if (problem := _tool_problem(report.root, tool)) is not None
    ]
    if problems:
        raise GateError(f"cannot run the gate: {'; '.join(problems)}")
    for role, line in steps:
        done = subprocess.run(["bash", "-c", line], cwd=report.root, check=False)
        if done.returncode in (126, 127):
            raise GateError(f"the {role} step could not start: {line}")
        if done.returncode != 0:
            print(
                f"resolve_gate.sh: the {role} step failed (exit {done.returncode}): {line}",
                file=sys.stderr,
            )
            return 1
        if role == "lint" and _run_post_lint_checks(report) != 0:
            return 1
    return 0


def _tool_problem(root: Path, tool: str) -> str | None:
    """Why *tool* cannot run. A known C++ tool must also pass its probe, as in --run."""
    if "/" in tool:
        return None if os.access(root / tool, os.X_OK) else f"{tool} not found"
    flag = PROBED_TOOLS.get(tool)
    if flag is not None:
        return tool_problem(tool, flag)
    return None if shutil.which(tool) is not None else f"{tool} not found"


def cpp_file(root: Path, name: str) -> int:
    """Exit 0 and say why when *name* counts as C++, exit 1 when it does not."""
    rel = _relative(root, name)
    suffix = Path(rel).suffix
    if suffix in SOURCE_SUFFIXES or suffix in HEADER_SUFFIXES:
        _say("cpp: yes")
        return 0
    if suffix == ".h" and is_cpp_header(root, find_database(root), rel):
        _say("cpp: yes")
        return 0
    _say("cpp: no")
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
    except (GateError, gd.ExplicitError) as error:
        print(f"resolve_gate.sh: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
