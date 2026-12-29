"""Turn the shared discovery output into the C++ gate lines, and print them."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import gate_discovery as gd
from cpp_commands import (
    format_command,
    generic_configure,
    suppressions_command,
    tidy_steps,
)
from cpp_project import (
    CI_NOTE,
    DEFAULTS_NOTE,
    GENERIC_BUILD,
    GENERIC_BUILD_STEP,
    GENERIC_TEST,
    GateError,
)
from cpp_report import config_line

if TYPE_CHECKING:
    from pathlib import Path

    from cpp_model import Report


@dataclass
class Resolved:
    source: str = "none"
    commands: dict[str, str] = field(default_factory=dict[str, str])
    notes: list[str] = field(default_factory=list[str])
    candidates: list[str] = field(default_factory=list[str])
    ask: str = ""
    generic: bool = False


def resolve(report: Report, discovery: str, status: int) -> Resolved:
    """Fill in what only C++ needs, in the gate that discovery found or a generic one."""
    resolved = _parse_discovery(discovery if status == 0 else "")
    if status != 0:
        resolved.notes.append(
            "gate discovery could not run (python3 3.11+ and gate_discovery.py are needed)"
        )
    explicit = resolved.source == "explicit"
    preset_names = gd.gate_preset_names(report.root, "cpp") if explicit else None
    if resolved.source == "cmake-preset" or preset_names is not None:
        _use_presets(report, resolved, preset_names or ("gate", "gate", "gate"))
    elif resolved.source == "none" and not resolved.ask:
        _use_defaults(report, resolved)
    ci = _ci_files(report.root)
    known = resolved.candidates
    resolved.candidates = known + [
        f"ci: {rel}" for rel in ci if not any(f"ci: {rel}:" in entry for entry in known)
    ]
    resolved.notes += report.notes
    if ci:
        resolved.notes.append(CI_NOTE)
    if resolved.generic:
        resolved.notes.append(DEFAULTS_NOTE)
    return resolved


def _parse_discovery(text: str) -> Resolved:
    found = Resolved()
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        value = value.strip()
        if not sep:
            continue
        if key == "source":
            found.source = value
        elif key in {"format", "lint", "test"}:
            found.commands[key] = value
        elif key == "note":
            found.notes.append(value)
        elif key == "candidate":
            found.candidates.append(value)
        elif key == "ask":
            found.ask = value
    return found


def _use_presets(
    report: Report, resolved: Resolved, names: tuple[str, str, str]
) -> None:
    plan = gd.preset_plan(report.root, names)
    if isinstance(plan, str):
        raise GateError(plan)
    resolved.commands["lint"] = plan.lint(tidy_steps(report, plan.binary_dir))
    fmt = format_command(report)
    if fmt is not None:
        _ = resolved.commands.setdefault("format", fmt)


def _use_defaults(report: Report, resolved: Resolved) -> None:
    resolved.generic = True
    resolved.source = "cmake"
    fmt = format_command(report)
    if fmt is not None:
        resolved.commands["format"] = fmt
    resolved.commands["lint"] = " && ".join(
        [generic_configure(), GENERIC_BUILD_STEP, *tidy_steps(report, GENERIC_BUILD)]
    )
    resolved.commands["test"] = GENERIC_TEST
    if not (report.root / "CMakeLists.txt").is_file():
        resolved.notes.append(
            "no CMakeLists.txt at the root; these defaults assume a CMake project"
        )


def _ci_files(root: Path) -> list[str]:
    workflows = root / ".github" / "workflows"
    found = sorted(workflows.glob("*.y*ml")) if workflows.is_dir() else []
    found += [root / rel for rel in gd.CI_FILES if (root / rel).is_file()]
    return [path.relative_to(root).as_posix() for path in found]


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
    out += [f"note: {note}" for note in dict.fromkeys(resolved.notes)]
    out += [f"candidate: {entry}" for entry in resolved.candidates]
    if resolved.ask:
        out.append(f"ask: {resolved.ask}")
    return "\n".join(out)
