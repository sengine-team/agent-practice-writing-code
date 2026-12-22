"""The notes cpp_gate.py prints: where a project's own rules make the gate weak."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_discovery as gd
from cpp_files import project_files
from cpp_project import (
    BARE_NOLINT,
    CORE_GROUPS,
    SHIPPED_FORMAT,
    SHIPPED_TIDY,
    GateError,
)
from cpp_tidy_config import read_tidy_config

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from cpp_database import Database
    from cpp_model import Report
    from cpp_tidy_config import TidyConfig


def weak_notes(rel: str, config: TidyConfig) -> list[str]:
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


def group_notes(report: Report) -> list[str]:
    """Notes on each tidy config a group uses, except the shipped one."""
    notes: list[str] = []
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
        notes += weak_notes(group.config, read_tidy_config(report.root / group.config))
    return notes


def preset_notes(preset_flags: dict[str, list[str]]) -> list[str]:
    """Notes on each configure preset that turns warnings off."""
    return [
        f"weak-gate: preset {name} sets {token}"
        for name, tokens in preset_flags.items()
        for token in tokens
        if token == "-w" or token.startswith("-Wno-")
    ]


def format_notes(report: Report) -> list[str]:
    if not report.format_file:
        return [
            "no .clang-format, so the format step is skipped; the gate never reflows "
            + "code with LLVM defaults"
        ]
    if report.is_shipped_copy(report.format_file, SHIPPED_FORMAT):
        return [
            f"{report.format_file} is a byte-identical copy of the shipped "
            + f"{SHIPPED_FORMAT}, so it is reported as shipped, not as a project choice"
        ]
    return []


def gcc_note(database: Database, flags: Sequence[str]) -> str:
    return (
        f"compile_commands.json in {database.directory} holds GCC-only options clang-tidy "
        f"cannot read ({', '.join(flags)}); tidy needs a database configured with clang++"
    )


def database_notes(report: Report) -> list[str]:
    if report.database is None:
        return []
    gcc = report.database.gcc_only()
    return [gcc_note(report.database, gcc)] if gcc else []


def _read_text(root: Path, rel: str, *, strict: bool) -> str | None:
    """A file's text, or None when it is gone, or unreadable and *strict* is off."""
    try:
        return (root / rel).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None  # tracked by git but deleted from the work tree: nothing to flag
    except OSError as error:
        if strict:
            raise GateError(f"{rel}: cannot read: {error}") from error
        return None


def _hits(
    root: Path, files: Sequence[str], found_in: Callable[[str], bool], *, strict: bool
) -> list[str]:
    """`path:line` for each line of *files* that *found_in* accepts."""
    hits: list[str] = []
    for rel in files:
        text = _read_text(root, rel, strict=strict)
        if text is None:
            continue
        hits += [
            f"{rel}:{number}"
            for number, line in enumerate(text.splitlines(), start=1)
            if found_in(line)
        ]
    return hits


def _first_and_more(hits: Sequence[str]) -> str:
    more = f" and {len(hits) - 1} more" if len(hits) > 1 else ""
    return f"{hits[0]}{more}"


def _build_files(root: Path) -> list[str]:
    """The CMake files git lists, plus the preset files that exist."""
    found = [
        name
        for name in project_files(root)
        if Path(name).name == "CMakeLists.txt" or name.endswith(".cmake")
    ]
    return found + [name for name in gd.PRESET_FILES if (root / name).is_file()]


def project_pattern_notes(root: Path, files: Sequence[str]) -> list[str]:
    """Existing patterns that break an always-applies rule: reported once, never rewritten."""
    notes: list[str] = []
    bare = _hits(
        root,
        files,
        lambda line: BARE_NOLINT.search(line) is not None,
        strict=False,
    )
    if bare:
        notes.append(
            f"project pattern: bare NOLINT at {_first_and_more(bare)}; it is left alone, "
            "and new code names the check and gives a reason"
        )
    flagged = _hits(root, _build_files(root), lambda line: "-Wno-" in line, strict=True)
    if flagged:
        notes.append(
            f"project pattern: -Wno- flag at {_first_and_more(flagged)}; it is left alone, "
            "and new code adds no -Wno- flag to pass the gate"
        )
    return notes
