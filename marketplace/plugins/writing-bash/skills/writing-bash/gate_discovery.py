# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/gate_discovery.py.tmpl
# Regenerate with: just hooks
"""Find a project's lint, typecheck and test commands without running anything.

usage: gate_discovery.py --lang python|rust|typescript|cpp|bash|posix --root <dir>
                         [--stage explicit|runners|custom|all] [--style padded|plain]
                         [--legacy-present]

One resolver shared by the python, rust, typescript and cpp
plugins. It reads files and never runs a project command. The order, first match wins:

  1. explicit   `[gate]` in <lang>-conventions.toml, at the root or a parent up to the git root
  2. runners    Makefile, justfile, mise, Taskfile, then the language's own runner
  3. custom     scripts named like check/lint/test, CI steps, README commands
  (the plugin's generic defaults follow, and the calling script prints them)

stdout is `key: value` lines:
    source: <explicit|makefile|justfile|mise|task|nox|tox|poe|hatch|pdm|cargo-alias|xtask|script|none>
    format: / fmt: / lint: / typecheck: / test:   the commands found
    note: <why a runner was skipped>
    candidate: <evidence of a custom setup that was reported, not run>
    ask: <present when candidates exist but none could be chosen>
Exit 0 when it ran, whether or not it found a gate. Exit 2 with a reason on stderr for a
broken explicit declaration. Exit 4 when this interpreter cannot read TOML (needs 3.11+).
"""

from __future__ import annotations

import argparse
import itertools
import os
import re
import shlex
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

# Isolated launchers (`python3 -I`) leave the script directory off sys.path, and the
# sibling modules below are rendered beside this file.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate_cmake import (
    CMAKE_GENERATED,
    PresetPlan,
    cmake_generated,
    gate_preset_names,
    preset_candidates,
    preset_commands,
    preset_plan,
)
from gate_cmake_presets import (
    PRESET_FILES,
    cache_variables,
    preset_field,
    read_presets,
)
from gate_profiles import (
    ALIASES,
    CI_FILES,
    CONVENTIONS,
    DOC_FILES,
    GENERIC_KEYS,
    JUSTFILES,
    LEGACY_KEYS,
    MAX_CI,
    MAX_DOC,
    PROFILES,
    SCRIPT_DIRS,
    SCRIPT_ROLE,
    SHELL_SCRIPT_ROLE,
    ExplicitError,
    LangProfile,
    Result,
    Runner,
    command_words,
    exe_missing,
    explicit_gate,
    find,
    find_conventions,
    pick,
    pick_gate,
    role_names,
)
from gate_runners import (
    NATIVE_RUNNERS,
    bare_format_note,
    just_runner,
    make_runner,
    native_runners,
)
from gate_runners_config import mise_runner, taskfile_runner

# Every name below was public in the single-file resolver. Callers and tests reach them
# through this module, so they stay importable from here.
__all__ = [
    "ALIASES",
    "CI_FILES",
    "CONVENTIONS",
    "DOC_FILES",
    "NATIVE_RUNNERS",
    "PRESET_FILES",
    "PROFILES",
    "ExplicitError",
    "LangProfile",
    "PresetPlan",
    "Result",
    "Runner",
    "cache_variables",
    "cmake_generated",
    "command_words",
    "find",
    "find_conventions",
    "gate_preset_names",
    "just_runner",
    "main",
    "make_runner",
    "mise_runner",
    "native_runners",
    "pick",
    "pick_gate",
    "preset_candidates",
    "preset_field",
    "preset_plan",
    "read_presets",
    "render",
    "role_names",
    "run_custom",
    "run_explicit",
    "run_runners",
    "script_candidates",
    "taskfile_runner",
]


# --- the ladder -----------------------------------------------------------------------------


def _skip_note(runner: Runner, lang: str) -> str | None:
    """Say why a runner that defines the needed tasks cannot be used."""
    needed = PROFILES[lang].required_roles
    relevant = [role for role in needed if find(runner, role, lang) is not None]
    if not relevant or not exe_missing(runner):
        return None
    return (
        f"{runner.where} defines {', '.join(relevant)} but `{runner.exe}` is not installed, "
        f"so the {runner.label} gate is skipped; install {runner.exe} to use it"
    )


def _partial_note(runner: Runner, lang: str) -> str | None:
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


def run_runners(root: Path, lang: str, result: Result) -> bool:
    notes = result.notes if result.notes is not None else []
    result.notes = notes
    passed_over: list[Runner] = []

    def partials() -> None:
        for runner in passed_over:
            note = _partial_note(runner, lang)
            if note is not None and note not in notes:
                notes.append(note)

    def usable(runner: Runner | None) -> Runner | None:
        if runner is None:
            return None
        # A recognized shell gate remains authoritative even without its runner.
        # The explicit full gate must report it incomplete, not pass defaults.
        if lang in {"bash", "posix"}:
            return runner
        note = _skip_note(runner, lang)
        if note is not None:
            notes.append(note)
            return None
        return runner

    def take(runner: Runner | None, commands: dict[str, str] | None) -> bool:
        if runner is None or commands is None:
            return False
        result.source, result.commands = runner.label, commands
        if lang in {"bash", "posix"} and exe_missing(runner):
            notes.append(
                f"{runner.where} gate requires `{runner.exe}`, which is not installed; "
                "the project gate is preserved and --full will be incomplete"
            )
        note = bare_format_note(runner, lang, commands)
        if note is not None:
            notes.append(note)
        return True

    profile = PROFILES[lang]
    make = make_runner(root)
    if lang in {"bash", "posix"} and make is not None:
        make = usable(Runner(make.label, make.where, "make", make.names, make.command))
    if make and profile.cmake_aware and cmake_generated(root / make.where):
        notes.append(
            f"{make.where} was generated by CMake (it starts with `{CMAKE_GENERATED}`), "
            "so it is skipped"
        )
        make = None
    if make and take(make, pick(make, lang)):
        return True
    just = just_runner(root, notes, lang=lang)
    just = usable(just)
    passed_over.extend(runner for runner in (make, just) if runner is not None)
    if just and take(just, pick(just, lang)):
        return True
    if make and take(make, pick_gate(make, lang, ("gate",))):
        return True
    if just and take(just, pick_gate(just, lang, ("gate", "check"))):
        return True
    for runner in (
        mise_runner(root),
        taskfile_runner(root),
        *native_runners(root, lang),
    ):
        runner = usable(runner)
        if runner and (
            take(runner, pick(runner, lang))
            or take(runner, pick_gate(runner, lang, ("gate", "check")))
        ):
            return True
        if runner:
            passed_over.append(runner)
    partials()
    if profile.cmake_aware:
        presets = preset_candidates(root)
        if presets:
            result.candidates = (
                presets + ci_candidates(root, lang) + doc_candidates(root, lang)
            )
            result.ask = (
                "CMakePresets.json defines presets, but not configure, build and test presets "
                "all named gate, and the resolver never guesses a preset; ask the owner, or name "
                "them with configure_preset, build_preset and test_preset in [gate] of "
                f"{CONVENTIONS[lang]}"
            )
            return True
    return False


def _is_script(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def script_candidates(root: Path, lang: str = "") -> dict[str, list[str]]:
    roles: dict[str, list[str]] = {}
    for directory in SCRIPT_DIRS:
        base = root / directory
        if not base.is_dir():
            continue
        for item in sorted(base.iterdir()):
            pattern = SHELL_SCRIPT_ROLE if lang in {"bash", "posix"} else SCRIPT_ROLE
            match = pattern.match(item.stem.lower()) if _is_script(item) else None
            if match is None:
                continue
            stem = match.group(1).replace("_", "-")
            role = {
                "syntax-check": "syntax",
                "check-syntax": "syntax",
                "format-check": "format",
                "check-format": "format",
                "shfmt-check": "format",
                "fmt-check": "format",
                "types": "typecheck",
                "type-check": "typecheck",
                "tests": "test",
                "fmt": "format",
                "check": "gate",
                "ci": "gate",
            }.get(stem, stem)
            roles.setdefault(role, []).append(f"./{directory}/{item.name}")
    return roles


def ci_candidates(root: Path, lang: str) -> list[str]:
    words = command_words(lang)
    files = (
        sorted((root / ".github/workflows").glob("*.y*ml"))
        if (root / ".github/workflows").is_dir()
        else []
    )
    files += [root / rel for rel in CI_FILES if (root / rel).is_file()]
    found: list[str] = []
    for path in files:
        label = path.relative_to(root).as_posix()
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            text = raw.strip()
            if not text or text.startswith(
                ("#", "uses:", "name:", "- name:", "- uses:")
            ):
                continue
            text = re.sub(
                r"^(?:-\s+)*(?:(?:run|script|command|commands|cmd):\s*)?", "", text
            )
            text = text.strip().strip("|>-").strip().strip("\"'")
            if not text or re.match(r"^[\w.-]+:(\s|$)", text) or not words.search(text):
                continue
            entry = f"ci: {label}: {text}"
            if entry not in found:
                found.append(entry)
            if len(found) >= MAX_CI:
                return found
    return found


def doc_candidates(root: Path, lang: str) -> list[str]:
    words = command_words(lang)
    found: list[str] = []
    for rel in DOC_FILES:
        path = root / rel
        if not path.is_file():
            continue
        heading = ""
        relevant = False
        fence = False
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if raw.startswith("```"):
                fence = not fence
                continue
            if not fence and raw.startswith("#"):
                heading = raw.lstrip("# ").strip()
                relevant = bool(
                    re.search(r"test|lint|check|develop|contribut|build", heading, re.IGNORECASE)
                )
                continue
            if not relevant:
                continue
            for text in (
                [raw.strip()]
                if fence or raw.startswith("    ")
                else re.findall(r"`([^`]+)`", raw)
            ):
                text = text.removeprefix("$ ").strip()
                if text and words.search(text):
                    entry = f"doc: {rel} under '{heading}': {text}"
                    if entry not in found:
                        found.append(entry)
                if len(found) >= MAX_DOC:
                    return found
    return found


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
    if lang in {"bash", "posix"}:
        single = {role: shlex.quote(path) for role, path in single.items()}
    clean = all(len(paths) == 1 for paths in roles.values())
    profile = PROFILES[lang]
    kept = ("format", *profile.required_roles)
    if clean and set(profile.required_roles) <= single.keys():
        result.commands = {
            role: single[role]
            for role in PROFILES[lang].print_order
            if role in kept and role in single
        }
    elif clean and lang in {"bash", "posix"} and set(roles) == {"gate"}:
        result.commands = {"test": single["gate"]}
    elif clean and profile.needs_typecheck and set(roles) == {"gate"}:
        result.commands = {"typecheck": single["gate"]}
    if result.commands is not None:
        result.source = "script"
        return True
    if roles or (lang in {"bash", "posix"} and candidates):
        listing = ", ".join(
            sorted(
                single.values()
                if clean
                else itertools.chain.from_iterable(roles.values())
            )
        )
        result.ask = (
            f"found scripts ({listing}) but cannot tell which command is the project gate; "
            "ask the owner, or add [gate] to "
            f"{CONVENTIONS[lang]} so the choice is explicit"
        )
    return result.commands is not None



def run_explicit(root: Path, lang: str, legacy_present: bool, result: Result) -> bool:
    if lang in {"bash", "posix"}:
        from shell_support import load_config

        try:
            config = load_config(root)
            configured = config.bash_gate if lang == "bash" else config.posix_gate
        except ValueError as error:
            raise ExplicitError(str(error)) from error
        commands = {
            role: value
            for role in PROFILES[lang].print_order
            if (value := getattr(configured, role)) is not None
        }
        if commands:
            result.source, result.commands = "explicit", commands
            return True
        return False
    path = find_conventions(root, lang)
    if path is None:
        return False
    gate = explicit_gate(path)
    if PROFILES[lang].cmake_aware and _run_explicit_presets(root, lang, gate, result):
        return True
    generic = {key: gate.get(key, "") for key in GENERIC_KEYS}
    for key, value in generic.items():
        if not isinstance(value, str):
            raise ExplicitError(f"[gate] {key} must be a string")
    given = {key: str(value) for key, value in generic.items() if value}
    if legacy_present:
        if given:
            raise ExplicitError(
                "[gate] cannot mix makefile, justfile or script keys with command keys"
            )
        return False
    names = {k: gate.get(k, "") for k in ("makefile", "justfile")}
    for key, value in names.items():
        if not isinstance(value, str):
            raise ExplicitError(f"[gate] {key} must be a string")
    named = {
        key: value for key, value in names.items() if isinstance(value, str) and value
    }
    if lang != "typescript" and any(k in gate for k in LEGACY_KEYS):
        raise ExplicitError(
            "[gate] *_script keys name package.json scripts; they apply to the typescript plugin only"
        )
    if not named and not given:
        return False
    if named and given:
        raise ExplicitError("[gate] cannot mix makefile or justfile with command keys")
    if len(named) > 1:
        raise ExplicitError("[gate] names both a makefile and a justfile")
    notes: list[str] = result.notes if result.notes is not None else []
    result.notes = notes
    if named:
        key, value = next(iter(named.items()))
        if key == "makefile":
            if value != "Makefile":
                raise ExplicitError(
                    "[gate] makefile must name the Makefile at the project root"
                )
            if PROFILES[lang].cmake_aware and cmake_generated(root / value):
                raise ExplicitError(
                    "[gate] makefile names a Makefile generated by CMake"
                )
            runner = make_runner(root, value)
        else:
            if value not in JUSTFILES:
                raise ExplicitError(
                    "[gate] justfile must be justfile, Justfile or .justfile"
                )
            if shutil.which("just") is None:
                raise ExplicitError(
                    "[gate] justfile needs `just`, which is not on PATH"
                )
            runner = just_runner(root, notes, value, lang)
            if runner is None:
                raise ExplicitError(
                    f"[gate] justfile {value} is missing or unusable: {'; '.join(notes)}"
                )
        if runner is None:
            raise ExplicitError(f"[gate] {key} {value} is missing")
        commands = pick(runner, lang)
        if commands is None:
            raise ExplicitError(
                f"[gate] {value} is missing required recipes that run without arguments"
            )
        result.source, result.commands = "explicit", commands
        note = bare_format_note(runner, lang, commands)
        if note is not None:
            notes.append(note)
        return True
    needed = PROFILES[lang].required_roles
    missing = [key for key in needed if key not in given]
    if missing:
        raise ExplicitError(f"[gate] is incomplete: missing {', '.join(missing)}")
    result.source, result.commands = "explicit", given
    return True


def _run_explicit_presets(
    root: Path, lang: str, gate: Mapping[str, object], result: Result
) -> bool:
    """[gate] names the configure, build and test presets: they win over every runner."""
    names = gate_preset_names(root, lang)
    if names is None:
        return False
    if any(gate.get(key) for key in (*GENERIC_KEYS, "makefile", "justfile")):
        raise ExplicitError(
            "[gate] cannot mix preset names with commands or a named runner"
        )
    plan = preset_plan(root, names)
    if isinstance(plan, str):
        raise ExplicitError(f"[gate] {plan}")
    result.source, result.commands = "explicit", preset_commands(plan)
    return True


def render(result: Result, lang: str, style: str) -> str:
    out = [f"source: {result.source}"]
    profile = PROFILES[lang]
    for role in profile.print_order:
        command = (result.commands or {}).get(role)
        if command is None:
            continue
        label = profile.format_label if role == "format" else role
        out.append(
            f"{label + ':':<11}{command}"
            if style == "padded"
            else f"{label}: {command}"
        )
    out += [f"note: {note}" for note in result.notes or []]
    out += [f"candidate: {entry}" for entry in result.candidates or []]
    if result.ask:
        out.append(f"ask: {result.ask}")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lang", required=True, choices=sorted(PROFILES))
    parser.add_argument("--root", required=True)
    parser.add_argument(
        "--stage", default="all", choices=["explicit", "runners", "custom", "all"]
    )
    parser.add_argument("--style", default="padded", choices=["padded", "plain"])
    parser.add_argument("--legacy-present", action="store_true")
    args = parser.parse_args(argv[1:])
    root = Path(args.root)
    result = Result(notes=[])
    stages = ["explicit", "runners", "custom"] if args.stage == "all" else [args.stage]
    try:
        for stage in stages:
            if stage == "explicit" and run_explicit(
                root, args.lang, args.legacy_present, result
            ):
                break
            if stage == "runners" and run_runners(root, args.lang, result):
                break
            if stage == "custom" and run_custom(root, args.lang, result):
                break
    except ExplicitError as error:
        print(str(error), file=sys.stderr)
        return 2
    print(render(result, args.lang, args.style))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))