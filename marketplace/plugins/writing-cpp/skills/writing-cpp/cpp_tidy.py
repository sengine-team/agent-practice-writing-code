"""Run clang-tidy for each group of files that shares its rules."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from typing import TYPE_CHECKING

from cpp_commands import file_regex, runnable, tidy_argv
from cpp_notes import gcc_note
from cpp_project import regex_escape
from cpp_run_tools import say
from cpp_tidy_config import read_tidy_config

if TYPE_CHECKING:
    from collections.abc import Sequence

    from cpp_database import Database
    from cpp_model import Report, TidyGroup


def run_tidy(report: Report, *, named: bool) -> tuple[int, str | None]:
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
    obstacle = _obstacle(report, database, named=named)
    if obstacle is not None:
        return 0, obstacle
    statuses: list[int] = []
    for group in report.groups:
        paths = (
            _compiled_paths(report, database, group) if runnable(report, group) else []
        )
        if paths:
            statuses.append(_run_group(report, database, group, paths))
    if not statuses:
        return 0, "no file to tidy is in compile_commands.json"
    return max(statuses), None


def _obstacle(report: Report, database: Database, *, named: bool) -> str | None:
    """Say why tidy cannot check these files, before any group runs."""
    gcc = database.gcc_only()
    if gcc:
        return gcc_note(database, gcc)
    if not report.units:
        return "no C++ translation unit to tidy among the files given"
    missing = _uncompiled(report, database) if named else []
    if not missing:
        return None
    return (
        f"{', '.join(missing)} not in {database.directory}/compile_commands.json, "
        "so tidy cannot check the named files; build them first"
    )


def _uncompiled(report: Report, database: Database) -> list[str]:
    spelled = database.lookup()
    return [
        rel
        for group in report.groups
        if runnable(report, group)
        for rel in group.files
        if os.path.realpath(report.root / rel) not in spelled
    ]


def _compiled_paths(report: Report, database: Database, group: TidyGroup) -> list[str]:
    """Spell the group's files as the database does, noting each one it lacks."""
    spelled = database.lookup()
    paths: list[str] = []
    for rel in group.files:
        found = spelled.get(os.path.realpath(report.root / rel))
        if found is None:
            say(
                f"note: {rel} is not in {database.directory}/compile_commands.json; skipped"
            )
        else:
            paths.append(found)
    return paths


def _run_group(
    report: Report, database: Database, group: TidyGroup, paths: Sequence[str]
) -> int:
    regex = _path_regex(report.root.resolve().as_posix(), paths)
    argv = tidy_argv(report, group, str(database.directory), regex)
    done = subprocess.run(
        argv, cwd=report.root, capture_output=True, text=True, check=False
    )
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    config = report.root / group.config
    if group.kind == "project" and not read_tidy_config(config).warnings_as_errors:
        count = len(re.findall(r": warning: ", done.stdout + done.stderr))
        plural = "" if count == 1 else "s"
        say(f"note: weak-gate: {count} warning{plural} under {group.config}")
    return 1 if done.returncode != 0 else 0


def _path_regex(prefix: str, paths: Sequence[str]) -> str:
    if all(path.startswith(prefix + "/") for path in paths):
        return file_regex(prefix, [path[len(prefix) + 1 :] for path in paths])
    return "^(" + "|".join(regex_escape(path) for path in sorted(paths)) + ")$"
