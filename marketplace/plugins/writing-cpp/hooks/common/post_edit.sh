#!/usr/bin/env bash
# post_edit.sh — Claude PostToolUse body for writing-cpp.
# Always exits 0 (non-blocking).
# When opt-in: formats the single touched file with clang-format (the safe autofix), then
# reports clang-format-check and clang-tidy findings for that file as advisory — those
# findings are never auto-fixed. Never configures, builds or runs tests: the read-only
# `resolve_gate.sh --run` is the only check it calls. Always tells the agent what it did.
set -euo pipefail
trap 'exit 0' ERR

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_lib.sh
source "$here/hook_lib.sh" || exit 0
gate="${WRITING_CPP_GATE_RESOLVER:-$hook_plugin_root/skills/writing-cpp/resolve_gate.sh}"

hook_path_owned() {
  case "$1" in
    *.cpp | *.cc | *.cxx | *.c++ | *.hpp | *.hh | *.hxx | *.h | *.ipp | *.tpp | *.cppm | *.ixx) ;;
    *) return 1 ;;
  esac
}
hook_not_owned="not a C++ source or header file"
hook_post_prepare
abs="$hook_abs"
repo="$hook_repo"

# Not part of any C++ project → silent exit 0. The root is the topmost build marker inside the
# repository (see has_cpp_config.sh), where the compile database is searched for.
project="$(bash "$here/has_cpp_config.sh" "$abs" "$repo")" || {
  hook_debug "skip: no C++ build or style marker found above $abs"
  exit 0
}

# A .h file may be C or C++. Format and check it only when the project says it is C++: a C++
# database entry for it, or a .cpp, .cc or .cxx beside it. Otherwise a C header would be
# reflowed with a C++ style.
if [[ "$abs" == *.h ]]; then
  if ! bash "$gate" --cpp-file "$project" "$abs" >/dev/null 2>&1; then
    hook_debug "skip: $abs is a .h file the project does not treat as C++"
    exit 0
  fi
fi

# --- Format autofix (the ONLY thing that may write to the repository).
# Scoped to exactly the touched file, and only when the project root has its own .clang-format
# or _clang-format: --style=file searches every ancestor up to /, so without that check a
# ~/.clang-format would reflow a project that has none, while --run skips its format step.
# --fallback-style=none keeps a project without a style file from LLVM defaults. A broken shim
# (on PATH but failing --version) counts as no clang-format: stay silent rather than invent
# findings.
applied=""
if ! clang-format --version >/dev/null 2>&1; then
  hook_debug "skip: clang-format is not available"
  exit 0
fi
if [[ -f "$project/.clang-format" || -f "$project/_clang-format" ]]; then
  h0="$(hook_file_hash "$abs")"
  if ! clang-format -i --style=file --fallback-style=none "$abs" >/dev/null 2>&1; then
    hook_debug "clang-format -i failed for $abs"
  fi
  h1="$(hook_file_hash "$abs")"
  if [[ "$h0" != "$h1" ]]; then
    applied="clang-format -i --style=file (scoped to this file only)"
  fi
fi

# --- Remaining diagnostics (read-only, scoped to this file): clang-format check,
# check_suppressions.sh, clang-tidy, and strict-ast.query at the project's resolved rules.
# Never auto-fixed, never builds, never runs tests.
rc=0
out="$(bash "$gate" --run "$project" "$abs" 2>&1)" || rc=$?

# Emit when we mutated the file's formatting and/or the gate found a violation. rc == 2 (the
# check could not run) with nothing applied is unknown: silence, never a claim of green.
if [[ -z "$applied" && "$rc" -ne 1 ]]; then
  hook_debug "skip: nothing to report (no format applied, gate exit $rc)"
  exit 0
fi
hook_debug "ran: clang-format applied=${applied:-none} gate exit=$rc; emitting advisory"

python3 - "$abs" "$applied" "$rc" "$out" <<'PY'
import json
import sys

abs_path, applied, rc_s, out = sys.argv[1:5]
rc = int(rc_s)
lines: list[str] = ["writing-cpp gate (clang-format + clang-tidy + suppressions + ast):"]
if applied:
    lines.append(
        f"Applied format autofix to {abs_path} — re-read this file before continuing."
    )
    lines.append(f"  applied: {applied}")
    lines.append(
        "Only formatting is auto-fixed; clang-tidy findings stay for you to fix."
    )
if rc == 1 and out.strip():
    lines.append("Remaining diagnostics (advisory, not auto-fixed):")
    lines.append(out.rstrip())
elif rc == 0 and applied:
    lines.append("No remaining diagnostics from the writing-cpp gate after formatting.")
elif rc == 2:
    lines.append(
        "writing-cpp gate could not run the advisory format/tidy pass on this file:"
    )
    lines.extend(
        line
        for line in out.splitlines()
        if line.startswith(("note:", "resolve_gate.sh:"))
    )
lines.append(
    "Hooks never satisfy DONE. Run the project gate "
    "(clang-format check + strict build + clang-tidy + ctest). "
    "Hook silence or exit-2 is unknown, not green."
)
print(
    json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": "\n".join(lines),
            }
        }
    )
)
PY
exit 0
