"""Run the shipped 9-rule clang-query AST pack against C++ translation units.

usage: cpp_ast.py -p <build-dir> [--root <dir>] [--only <rel>...] <unit>...

Exit codes: 0 clean, 1 findings reported, 2 clang-query could not run.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Sequence


@dataclass(frozen=True)
class AstTarget:
    root: Path
    skill_dir: Path
    build_dir: Path | str
    units: Sequence[str]
    only_files: Sequence[str] | None = None
    skip_extern_c: bool = False


SHIPPED_AST_RULES: Final = "strict-ast.query"
_QUERY_TIMEOUT: Final = 120.0
_PROBE_TIMEOUT: Final = 20.0
_NOTE_RE: Final = re.compile(r'^(.+?):(\d+):(\d+): note: "([a-z0-9-]+)" binds here$')
_EXCLUDED_RE: Final = re.compile(
    r"(^|/)(build[^/]*|_deps|third_party|vendor|external)/"
)

RULE_MESSAGES: Final[dict[str, str]] = {
    "const-smart-ptr-ref": (
        "pass T& or const T& instead of const shared_ptr<T>& / const unique_ptr<T>&"
    ),
    "throw-e-slicing": (
        "rethrow with bare `throw;` instead of `throw e;` to avoid slicing"
    ),
    "cv-wait-without-pred": (
        "pass a predicate to condition_variable wait/wait_for/wait_until"
    ),
    "extern-c-without-noexcept": (
        'mark `extern "C"` definitions `noexcept` and catch exceptions at the boundary'
    ),
    "smart-ptr-from-raw-get": (
        "constructing or resetting a smart pointer from `.get()` causes double free"
    ),
    "swallowing-catch-all": (
        "`catch (...)` swallows without rethrowing, wrapping, capturing, or returning"
    ),
    "container-push-back-slicing": (
        "`push_back` slices a derived object into a base-value container"
    ),
    "map-operator-bracket-read": (
        "map `operator[]` used as a read inserts a default entry; use `at`/`find`/`contains`"
    ),
    "vector-erase-begin-in-loop": (
        "`std::vector::erase(begin)` inside a loop is O(N^2); use `std::deque` or `std::erase_if`"
    ),
}


def clang_query_problem() -> str | None:
    """Why clang-query cannot run, or None when `clang-query --version` succeeds."""
    if shutil.which("clang-query") is None:
        return "clang-query is not on PATH"
    try:
        done = subprocess.run(
            ["clang-query", "--version"],
            capture_output=True,
            check=False,
            timeout=_PROBE_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return f"clang-query --version could not start: {error}"
    return (
        None
        if done.returncode == 0
        else f"clang-query --version exited {done.returncode}"
    )


def _normalize_hit(raw_path: str, root: Path) -> str | None:
    path = Path(raw_path)
    resolved = (path if path.is_absolute() else root / path).resolve()
    try:
        rel = resolved.relative_to(root.resolve()).as_posix()
    except ValueError:
        return None
    if _EXCLUDED_RE.search(rel):
        return None
    return rel


def parse_findings(
    stdout: str,
    root: Path,
    *,
    only_files: set[str] | None = None,
    skip_extern_c: bool = False,
) -> list[str]:
    """Parse `clang-query` diagnostic notes into sorted, deduplicated finding lines."""
    hits: set[tuple[str, int, int, str]] = set()
    for line in stdout.splitlines():
        match = _NOTE_RE.match(line)
        if match is None:
            continue
        raw_path, line_no, col_no, rule = match.groups()
        if rule not in RULE_MESSAGES:
            continue
        if skip_extern_c and rule == "extern-c-without-noexcept":
            continue
        rel = _normalize_hit(raw_path, root)
        if rel is None:
            continue
        if only_files is not None and rel not in only_files:
            continue
        hits.add((rel, int(line_no), int(col_no), rule))
    return [
        f"{rel}:{line_no}:{col_no}: error: {RULE_MESSAGES[rule]} [writing-cpp-ast:{rule}]"
        for rel, line_no, col_no, rule in sorted(hits)
    ]


def _preflight_problem(target: AstTarget) -> str | None:
    if not (target.skill_dir / SHIPPED_AST_RULES).is_file():
        return f"{SHIPPED_AST_RULES} not found in {target.skill_dir}"
    problem = clang_query_problem()
    if problem is not None:
        return f"{problem}, so AST structural checks were skipped"
    return None


def run_ast_checks(target: AstTarget) -> tuple[int, list[str], str | None]:
    """Run `strict-ast.query` on *target*; return (status, findings, skip_or_error_note)."""
    note = _preflight_problem(target)
    if note is not None or not target.units:
        return 0, [], note
    cmd = [
        "clang-query",
        "-p",
        str(target.build_dir),
        "-f",
        str(target.skill_dir / SHIPPED_AST_RULES),
        *target.units,
    ]
    try:
        done = subprocess.run(
            cmd,
            cwd=target.root,
            capture_output=True,
            text=True,
            check=False,
            timeout=_QUERY_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return 0, [], f"clang-query failed to run: {error}"
    allowed = set(target.only_files) if target.only_files is not None else None
    findings = parse_findings(
        done.stdout, target.root, only_files=allowed, skip_extern_c=target.skip_extern_c
    )
    if findings:
        return 1, findings, None
    err_note: str | None = None
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).strip().splitlines()[:1]
        msg = detail[0] if detail else f"exit {done.returncode}"
        err_note = f"clang-query exited {done.returncode} ({msg}); AST checks skipped"
    return 0, [], err_note


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="cpp_ast.py")
    _ = parser.add_argument("-p", "--build-dir", required=True)
    _ = parser.add_argument("--root", default=".")
    _ = parser.add_argument("--only", action="append", default=None)
    _ = parser.add_argument("--skip-extern-c", action="store_true")
    _ = parser.add_argument("units", nargs="+")
    args = parser.parse_args(argv)
    target = AstTarget(
        root=Path(str(args.root)).resolve(),
        skill_dir=Path(__file__).resolve().parent,
        build_dir=str(args.build_dir),
        units=[str(u) for u in args.units],
        only_files=[str(f) for f in args.only] if args.only else None,
        skip_extern_c=bool(args.skip_extern_c),
    )
    status, findings, note = run_ast_checks(target)
    for line in findings:
        print(line)
    if note:
        print(f"note: {note}", file=sys.stderr)
        return 2
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
