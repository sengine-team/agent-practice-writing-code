"""What governs each C++ file: the tidy groups and the report cpp_gate.py prints from."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cpp_database import declared_std, find_database, preset_flags
from cpp_files import cpp_files, including_unit, project_files
from cpp_model import Report, TidyGroup
from cpp_notes import (
    database_notes,
    format_notes,
    group_notes,
    preset_notes,
    project_pattern_notes,
)
from cpp_project import (
    FORMAT_FILES,
    SHIPPED_FORMAT,
    SHIPPED_TIDY,
    STYLE_GUIDES_WITHOUT_EXCEPTIONS,
    Exceptions,
    read_overrides,
    style_guide,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from cpp_project import Override


def nearest_tidy(root: Path, rel: str) -> str | None:
    """The .clang-tidy clang-tidy would read for *rel*, looking no higher than the root."""
    directory = (root / rel).parent
    while True:
        candidate = directory / ".clang-tidy"
        if candidate.is_file():
            return candidate.relative_to(root).as_posix()
        if directory == root or root not in directory.parents:
            return None
        directory = directory.parent


def tidy_groups(
    root: Path, units: Sequence[str], overrides: Sequence[Override]
) -> list[TidyGroup]:
    """Group translation units by the rules that govern them: override, nearest config, shipped."""
    project: dict[str, list[str]] = {}
    overridden: dict[str, list[str]] = {}
    shipped: list[str] = []
    tidy_overrides = [entry for entry in overrides if entry.key == "tidy_config"]
    for rel in sorted(units):
        override = next((entry for entry in tidy_overrides if entry.matches(rel)), None)
        if override is not None:
            overridden.setdefault(override.value, []).append(rel)
            continue
        config = nearest_tidy(root, rel)
        if config is None:
            shipped.append(rel)
        else:
            project.setdefault(config, []).append(rel)
    groups = [
        TidyGroup("project", config, tuple(files), forced=False)
        for config, files in sorted(project.items())
    ]
    groups += [
        TidyGroup("override", config, tuple(files), forced=False)
        for config, files in overridden.items()
    ]
    if shipped:
        groups.append(TidyGroup("shipped", SHIPPED_TIDY, tuple(shipped), forced=True))
    return groups


def _route_headers(report: Report, named: Sequence[str]) -> None:
    """Decide how each named header is checked.

    A header the database compiles itself is tidied as a unit. Any other C++ header is tidied
    through a translation unit that includes it, which is added to the units. A header nothing
    includes cannot be checked and is listed in `unchecked`. A named `.h` that is not C++ is
    listed in `not_cpp`.
    """
    named_set = set(report.headers) | set(report.units)
    report.not_cpp = [
        name for name in named if Path(name).suffix == ".h" and name not in named_set
    ]
    database = report.database
    if database is None:
        return
    spelled = database.lookup()
    for rel in report.headers:
        if os.path.realpath(report.root / rel) in spelled:
            report.units.append(rel)
            continue
        unit = including_unit(report.root, database, rel)
        if unit is None:
            report.unchecked.append(
                f"{rel} is not in {database.directory}/compile_commands.json and no "
                "translation unit in it includes it, so tidy cannot check it"
            )
        else:
            if unit not in report.units:
                report.units.append(unit)
            report.notes.append(f"{rel} is tidied through {unit}, which includes it")


def build_report(
    root: Path, skill_dir: Path, files: Sequence[str] | None = None
) -> Report:
    overrides = read_overrides(root)
    all_files = project_files(root)
    database = find_database(root)
    units, headers = cpp_files(
        files if files is not None else all_files, root, database
    )
    report = Report(root, skill_dir, overrides, database, units, headers)
    if files is not None:
        _route_headers(report, files)
    report.groups = tidy_groups(root, report.units, overrides)
    report.format_file = next(
        (name for name in FORMAT_FILES if (root / name).is_file()), ""
    )
    all_units, all_headers = cpp_files(all_files)
    report.notes += [
        *group_notes(report),
        *preset_notes(preset_flags(root)),
        *format_notes(report),
        *database_notes(report),
        *(entry.note() for entry in overrides),
        *project_pattern_notes(root, [*all_units, *all_headers]),
    ]
    return report


def exception_policy(report: Report) -> Exceptions:
    forbidden = any(
        "-fno-exceptions" in tokens for tokens in preset_flags(report.root).values()
    )
    if report.database is not None:
        forbidden = forbidden or any(
            "-fno-exceptions" in entry.args for entry in report.database.entries
        )
    values = {entry.value for entry in report.overrides if entry.key == "exceptions"}
    if forbidden or "forbidden" in values:
        return "forbidden"
    if style_guide(report.root) in STYLE_GUIDES_WITHOUT_EXCEPTIONS:
        return "forbidden"
    return "allowed" if "allowed" in values else "unknown"


def config_line(report: Report, source: str) -> str:
    labels: list[str] = []
    shipped = False
    for group in report.groups:
        if group.kind == "shipped" or (
            group.kind == "project"
            and report.is_shipped_copy(group.config, SHIPPED_TIDY)
        ):
            shipped = True
        elif group.config not in labels:
            labels.append(group.config)
    labels += ["shipped"] if shipped else []
    tidy = ",".join(labels) or "none"
    if not report.format_file:
        fmt = "none"
    elif report.is_shipped_copy(report.format_file, SHIPPED_FORMAT):
        fmt = "shipped"
    else:
        fmt = report.format_file
    return (
        f"config: gate={source} tidy={tidy} format={fmt} std={declared_std(report.database)} "
        f"exceptions={exception_policy(report)} overrides={len(report.overrides)}"
    )
