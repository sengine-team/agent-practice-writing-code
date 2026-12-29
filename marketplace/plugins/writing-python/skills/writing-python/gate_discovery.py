# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/gate_discovery.py.tmpl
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
import sys
from pathlib import Path

# Isolated launchers (`python3 -I`) leave the script directory off sys.path, and the
# sibling modules below are rendered beside this file.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate_cmake import (
    PresetPlan,
    cmake_generated,
    gate_preset_names,
    preset_candidates,
    preset_plan,
)
from gate_cmake_presets import PRESET_FILES, cache_variables, preset_field, read_presets
from gate_profiles import (
    ALIASES,
    CI_FILES,
    CONVENTIONS,
    DOC_FILES,
    PROFILES,
    ExplicitError,
    LangProfile,
    Result,
    Runner,
    command_words,
    find,
    find_conventions,
    pick,
    pick_gate,
    role_names,
)
from gate_runners import NATIVE_RUNNERS, just_runner, make_runner, native_runners
from gate_runners_config import mise_runner, taskfile_runner
from gate_search.custom import run_custom
from gate_search.declared import run_explicit
from gate_search.evidence import script_candidates
from gate_search.ladder import run_runners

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
