# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/gate_runners.py.tmpl
# Regenerate with: just hooks
"""Readers for each task runner's own files: Make, just, cargo aliases, xtask and the native set.

Every reader returns a Runner or None and never runs a project command. mise, Task, poe, hatch
and pdm are read in gate_runners_config.py; nox and tox in gate_runners_python.py.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from gate_cmake import cmake_preset_runner
from gate_profiles import (
    ALIASES,
    JUSTFILES,
    PROFILES,
    Runner,
    as_table,
    exe_missing,
    find,
    read_toml,
)
from gate_runners_config import (
    hatch_runner,
    pdm_runner,
    poe_runner,
)
from gate_runners_python import nox_runner, tox_runner

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

# --- reading each runner's own files --------------------------------------------------------


def make_runner(root: Path, name: str = "Makefile") -> Runner | None:
    path = root / name
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    names = frozenset(
        re.findall(r"^([A-Za-z0-9][A-Za-z0-9_./-]*)\s*::?(?!=)", text, re.MULTILINE)
    )
    return Runner("makefile", name, None, names, lambda task: f"make {task}")


def _shown_recipes(lang: str) -> tuple[str, ...]:
    profile = PROFILES[lang]
    if profile.needs_typecheck:
        return (*profile.required_roles, "gate", "check")
    if profile.format_names is None:
        return (profile.format_label, *profile.required_roles)
    return (*ALIASES["format"], *profile.format_names, *profile.required_roles)


def just_runner(
    root: Path, notes: list[str], name: str | None = None, lang: str = "python"
) -> Runner | None:
    justfile = name or next((c for c in JUSTFILES if (root / c).is_file()), None)
    if justfile is None or not (root / justfile).is_file():
        return None
    import justfile_recipes as jr

    path = root / justfile
    try:
        source = path.read_text(encoding="utf-8")
        engine, usable = jr.usable_recipes(
            path, source, allow_execution=lang not in {"bash", "posix"}
        )
    except jr.JustRejected as error:
        notes.append(f"{justfile} found but unusable: {error}; using the next rung")
        return None
    except (OSError, UnicodeDecodeError) as error:
        notes.append(f"{justfile} found but unreadable: {error}; using the next rung")
        return None
    if engine == "parser" and lang not in {"bash", "posix"}:
        shown = [r for r in _shown_recipes(lang) if r in usable]
        if shown:
            notes.append(
                f"{justfile} defines {', '.join(shown)} but `just` is not installed, "
                "so the justfile gate is skipped; install just to use it"
            )
        return None
    prefix = f"just --justfile {justfile}" if name else "just"
    return Runner(
        "justfile", justfile, "just", frozenset(usable), lambda task: f"{prefix} {task}"
    )


def cargo_alias_runner(root: Path) -> Runner | None:
    for rel in (".cargo/config.toml", ".cargo/config"):
        aliases = as_table(read_toml(root / rel).get("alias"))
        if aliases:
            names = frozenset(aliases)
            # `cargo test` is built in, so a project that only aliases `lint` still has a test step.
            return Runner(
                "cargo-alias",
                rel,
                "cargo",
                names | {"test"},
                lambda task: f"cargo {task}",
            )
    return None


def xtask_runner(root: Path) -> Runner | None:
    for rel in ("xtask", "crates/xtask"):
        crate = root / rel
        if not (crate / "Cargo.toml").is_file():
            continue
        words: set[str] = set()
        for source in (crate / "src").rglob("*.rs"):
            text = source.read_text(encoding="utf-8", errors="replace")
            words.update(re.findall(r'"([a-z][a-z-]*)"', text))
        aliased = "xtask" in as_table(read_toml(root / ".cargo/config.toml").get("alias"))
        prefix = "cargo xtask" if aliased else f"cargo run --package {crate.name} --"
        return Runner(
            "xtask",
            f"{rel}/src",
            "cargo",
            frozenset(words),
            lambda task, prefix=prefix: f"{prefix} {task}",
        )
    return None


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


NATIVE_RUNNERS: dict[str, Callable[[Path], Runner | None]] = {
    "nox": nox_runner,
    "tox": tox_runner,
    "poe": poe_runner,
    "hatch": hatch_runner,
    "pdm": pdm_runner,
    "cargo-alias": cargo_alias_runner,
    "xtask": xtask_runner,
    "cmake-preset": cmake_preset_runner,
}


def native_runners(root: Path, lang: str) -> list[Runner]:
    found = [NATIVE_RUNNERS[name](root) for name in PROFILES[lang].native_runners]
    return [runner for runner in found if runner is not None]

