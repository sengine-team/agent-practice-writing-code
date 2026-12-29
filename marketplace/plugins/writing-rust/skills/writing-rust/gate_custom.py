# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/gate_custom.py.tmpl
# Regenerate with: just hooks
"""Take the project's own scripts as its gate, or ask which one is.

Imported by gate_discovery.py from the same folder; it runs nothing.
"""

from __future__ import annotations

import itertools
import shlex
from typing import TYPE_CHECKING

from gate_evidence import ci_candidates, doc_candidates, script_candidates
from gate_profiles import CONVENTIONS, PROFILES, Result

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def run_custom(root: Path, lang: str, result: Result) -> bool:
    roles = script_candidates(root, lang)
    candidates = [
        f"script: {path}  ({role})"
        for role, paths in sorted(roles.items())
        for path in paths
    ]
    candidates += ci_candidates(root, lang) + doc_candidates(root, lang)
    result.candidates = candidates
    single = {role: paths[0] for role, paths in roles.items() if len(paths) == 1}
    shell = lang in {"bash", "posix"}
    if shell:
        single = {role: shlex.quote(path) for role, path in single.items()}
    clean = all(len(paths) == 1 for paths in roles.values())
    scripted = _script_commands(lang, roles, single, clean=clean)
    if scripted is not None:
        result.commands = scripted
    if result.commands is not None:
        result.source = "script"
        return True
    if roles or (shell and candidates):
        result.ask = _ask_about_scripts(lang, roles, single, clean=clean)
    return result.commands is not None


def _script_commands(
    lang: str, roles: Mapping[str, list[str]], single: Mapping[str, str], *, clean: bool
) -> dict[str, str] | None:
    profile = PROFILES[lang]
    shell = lang in {"bash", "posix"}
    if clean and set(profile.required_roles) <= single.keys():
        kept = ("format", *profile.required_roles)
        return {
            role: single[role]
            for role in profile.print_order
            if role in kept and role in single
        }
    if clean and set(roles) == {"gate"}:
        if shell:
            return {"test": single["gate"]}
        if profile.needs_typecheck:
            return {"typecheck": single["gate"]}
    return None


def _ask_about_scripts(
    lang: str, roles: Mapping[str, list[str]], single: Mapping[str, str], *, clean: bool
) -> str:
    paths = single.values() if clean else itertools.chain.from_iterable(roles.values())
    return (
        f"found scripts ({', '.join(sorted(paths))}) but cannot tell which command is the "
        "project gate; ask the owner, or add [gate] to "
        f"{CONVENTIONS[lang]} so the choice is explicit"
    )
