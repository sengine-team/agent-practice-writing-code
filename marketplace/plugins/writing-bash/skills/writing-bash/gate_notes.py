# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/gate_notes.py.tmpl
# Regenerate with: just hooks
"""Plain-language notes on why a task runner was skipped or only partly used.

Imported by gate_discovery.py from the same folder; it reads nothing from disk and runs nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from gate_profiles import ALIASES, PROFILES, Runner, exe_missing, find

if TYPE_CHECKING:
    from collections.abc import Mapping


def bare_format_note(
    runner: Runner, lang: str, commands: Mapping[str, str]
) -> str | None:
    """Say why a `format` or `fmt` recipe was not taken as the format check."""
    if PROFILES[lang].format_names is None or "format" in commands:
        return None
    bare = [name for name in ALIASES["format"] if name in runner.names]
    if not bare:
        return None
    shown = ", ".join(f"`{name}`" for name in bare)
    return (
        f"{runner.where} defines a bare {shown} target, which usually rewrites files, so it is "
        "not used as the format check; only check-style names such as format-check count"
    )


def skip_note(runner: Runner, lang: str) -> str | None:
    """Say why a runner that defines the needed tasks cannot be used."""
    needed = PROFILES[lang].required_roles
    relevant = [role for role in needed if find(runner, role, lang) is not None]
    if not relevant or not exe_missing(runner):
        return None
    return (
        f"{runner.where} defines {', '.join(relevant)} but `{runner.exe}` is not installed, "
        f"so the {runner.label} gate is skipped; install {runner.exe} to use it"
    )


def partial_note(runner: Runner, lang: str) -> str | None:
    """Say which required recipes a runner lacks when it defines only some of them."""
    needed = PROFILES[lang].required_roles
    found = [role for role in needed if find(runner, role, lang) is not None]
    missing = [role for role in needed if role not in found]
    if not found or not missing:
        return None
    return (
        f"{runner.where} defines {', '.join(found)} but not {', '.join(missing)}, so the "
        f"{runner.label} gate is not used; add the missing "
        f"recipe{'s' if len(missing) > 1 else ''} to use it"
    )
