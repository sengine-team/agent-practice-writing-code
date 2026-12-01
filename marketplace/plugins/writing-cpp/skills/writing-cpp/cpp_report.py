"""The tidy plan and gate commands cpp_gate.py prints: what governs each file and how to run it."""

from __future__ import annotations

import hashlib
import os
import shlex
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_discovery as gd
from cpp_project import (
    BARE_NOLINT,
    CORE_GROUPS,
    FORCED_ERRORS,
    FORMAT_FILES,
    SHIPPED_FORMAT,
    SHIPPED_TIDY,
    STYLE_GUIDES_WITHOUT_EXCEPTIONS,
    Database,
    Exceptions,
    GateError,
    Override,
    TidyConfig,
    cpp_files,
    declared_std,
    find_database,
    including_unit,
    preset_flags,
    project_files,
    read_overrides,
    read_tidy_config,
    regex_escape,
    style_guide,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

# --- what governs each file ---------------------------------------------------------------------


@dataclass(frozen=True)
class TidyGroup:
    """Files tidied with one command. kind says where the rules come from."""

    kind: Literal["project", "override", "shipped"]
    config: str
    files: tuple[str, ...]
    forced: bool


@dataclass
class Report:
    """Everything the resolver decided about a project, before any command runs."""

    root: Path
    skill_dir: Path
    overrides: list[Override]
    database: Database | None
    units: list[str]
    headers: list[str]
    groups: list[TidyGroup] = field(default_factory=list)
    format_file: str = ""
    notes: list[str] = field(default_factory=list)
    # Named headers no translation unit in the database includes: a check that cannot be made.
    unchecked: list[str] = field(default_factory=list)
    # Named `.h` files that are not C++: nothing for this gate to check.
    not_cpp: list[str] = field(default_factory=list)

    @property
    def shipped_tidy(self) -> Path:
        return self.skill_dir / SHIPPED_TIDY

    def is_shipped_copy(self, rel: str, shipped: str) -> bool:
        return _same_bytes(self.root / rel, self.skill_dir / shipped)


def _same_bytes(left: Path, right: Path) -> bool:
    try:
        return (
            hashlib.sha256(left.read_bytes()).digest()
            == hashlib.sha256(right.read_bytes()).digest()
        )
    except OSError:
        return False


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


def _weak_notes(rel: str, config: TidyConfig) -> list[str]:
    notes: list[str] = []
    if config.inherits:
        notes.append(
            f"{rel} sets InheritParentConfig, so clang-tidy merges it with its parent "
            "configs itself; the resolver lists the file it found and does not resolve it"
        )
    if config.enables_nothing and not config.inherits:
        notes.append(f"weak-gate: {rel} enables no checks, so its files are not tidied")
    checks = config.checks or ()
    notes.extend(
        f"weak-gate: {rel} disables the core group {group}-*"
        for group in CORE_GROUPS
        if f"-{group}-*" in checks or f"-{group}*" in checks
    )
    if not config.warnings_as_errors and not config.inherits:
        notes.append(f"weak-gate: warnings are not errors in {rel}")
    return notes


def _project_pattern_notes(root: Path, files: Sequence[str]) -> list[str]:
    """Existing patterns that break an always-applies rule: reported once, never rewritten."""
    notes: list[str] = []
    bare: list[str] = []
    for rel in files:
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        bare += [
            f"{rel}:{number}"
            for number, line in enumerate(text.splitlines(), start=1)
            if BARE_NOLINT.search(line)
        ]
    if bare:
        more = f" and {len(bare) - 1} more" if len(bare) > 1 else ""
        notes.append(
            f"project pattern: bare NOLINT at {bare[0]}{more}; it is left alone, and new code "
            "names the check and gives a reason"
        )
    build_files = [
        p
        for p in project_files(root)
        if Path(p).name == "CMakeLists.txt" or p.endswith(".cmake")
    ]
    build_files += [name for name in gd.PRESET_FILES if (root / name).is_file()]
    flagged: list[str] = []
    for rel in build_files:
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            continue  # tracked by git but deleted from the work tree: nothing to flag
        except OSError as error:
            raise GateError(f"{rel}: cannot read: {error}") from error
        flagged += [
            f"{rel}:{number}"
            for number, line in enumerate(text.splitlines(), start=1)
            if "-Wno-" in line
        ]
    if flagged:
        more = f" and {len(flagged) - 1} more" if len(flagged) > 1 else ""
        notes.append(
            f"project pattern: -Wno- flag at {flagged[0]}{more}; it is left alone, and new "
            "code adds no -Wno- flag to pass the gate"
        )
    return notes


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
    notes = report.notes
    for group in report.groups:
        if group.kind == "shipped":
            continue
        if group.kind == "project" and report.is_shipped_copy(
            group.config, SHIPPED_TIDY
        ):
            notes.append(
                f"{group.config} is a byte-identical copy of the shipped {SHIPPED_TIDY}, so it "
                "is reported as shipped, not as a project choice"
            )
            continue
        notes += _weak_notes(group.config, read_tidy_config(root / group.config))
    for name, tokens in preset_flags(root).items():
        for token in tokens:
            if token == "-w" or token.startswith("-Wno-"):
                notes.append(f"weak-gate: preset {name} sets {token}")
    if not report.format_file:
        notes.append(
            "no .clang-format, so the format step is skipped; the gate never reflows code "
            "with LLVM defaults"
        )
    elif report.is_shipped_copy(report.format_file, SHIPPED_FORMAT):
        notes.append(
            f"{report.format_file} is a byte-identical copy of the shipped {SHIPPED_FORMAT}, "
            "so it is reported as shipped, not as a project choice"
        )
    if report.database is not None:
        gcc = report.database.gcc_only()
        if gcc:
            notes.append(gcc_note(report.database, gcc))
    notes += [entry.note() for entry in overrides]
    all_units, all_headers = cpp_files(all_files)
    notes += _project_pattern_notes(root, [*all_units, *all_headers])
    return report


def gcc_note(database: Database, flags: Sequence[str]) -> str:
    return (
        f"compile_commands.json in {database.directory} holds GCC-only options clang-tidy "
        f"cannot read ({', '.join(flags)}); tidy needs a database configured with clang++"
    )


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


# --- the commands -----------------------------------------------------------------------------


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
