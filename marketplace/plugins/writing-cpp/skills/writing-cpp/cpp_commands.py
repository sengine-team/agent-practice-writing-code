"""The commands cpp_gate.py prints: run-clang-tidy and clang-format lines for a report."""

from __future__ import annotations

import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cpp_project import FORCED_ERRORS, SHIPPED_TIDY, regex_escape
from cpp_tidy_config import read_tidy_config

if TYPE_CHECKING:
    from collections.abc import Sequence

    from cpp_model import Report, TidyGroup


def file_regex(prefix: str, paths: Sequence[str]) -> str:
    """run-clang-tidy matches a regex on absolute paths; anchor it so it names exactly *paths*."""
    alternatives = "|".join(regex_escape(path) for path in sorted(paths))
    return f"^{regex_escape(prefix)}/({alternatives})$"


def tidy_argv(report: Report, group: TidyGroup, build: str, regex: str) -> list[str]:
    argv = ["run-clang-tidy", "-p", build, "-quiet"]
    if group.kind == "shipped":
        argv.append(f"-config-file={report.shipped_tidy}")
    elif group.kind == "override":
        argv.append(f"-config-file={group.config}")
    if group.forced:
        argv.append("-warnings-as-errors=*")
    return [*argv, regex]


def runnable(report: Report, group: TidyGroup) -> bool:
    if group.kind != "project" or report.is_shipped_copy(group.config, SHIPPED_TIDY):
        return True
    config = read_tidy_config(report.root / group.config)
    return config.inherits or not config.enables_nothing


def tidy_steps(report: Report, build: str) -> list[str]:
    prefix = report.root.resolve().as_posix()
    steps: list[str] = []
    for group in report.groups:
        if not runnable(report, group):
            continue
        argv = tidy_argv(report, group, build, file_regex(prefix, group.files))
        text = " ".join(shlex.quote(arg) for arg in argv)
        steps.append(text.replace("'-warnings-as-errors=*'", FORCED_ERRORS))
    return steps


def format_groups(report: Report, files: Sequence[str]) -> list[tuple[str, list[str]]]:
    """Files by clang-format style: the project file, or a format_config override."""
    style_overrides = [
        entry for entry in report.overrides if entry.key == "format_config"
    ]
    groups: dict[str, list[str]] = {}
    for rel in sorted(files):
        entry = next((o for o in style_overrides if o.matches(rel)), None)
        groups.setdefault("" if entry is None else entry.value, []).append(rel)
    return sorted(groups.items())


def format_argv(style: str, files: Sequence[str]) -> list[str]:
    flag = [f"--style=file:{style}"] if style else []
    return ["clang-format", "--dry-run", "-Werror", *flag, *files]


def format_command(report: Report) -> str | None:
    if not report.format_file:
        return None
    files = [*report.units, *report.headers]
    if not files:
        return None
    return " && ".join(
        " ".join(shlex.quote(arg) for arg in format_argv(style, group))
        for style, group in format_groups(report, files)
    )
