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
# shellcheck source=hook_debug.sh
if [[ -f "$here/hook_debug.sh" ]]; then source "$here/hook_debug.sh"; else hook_debug() { return 0; }; fi
plugin_root="${CLAUDE_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}"
gate="${WRITING_CPP_GATE_RESOLVER:-$plugin_root/skills/writing-cpp/resolve_gate.sh}"
ledger="${WRITING_CPP_TOUCH_LEDGER:-$here/cpp_touch_ledger.py}"
git_cmd="${WRITING_CPP_GIT:-git}"
hook_cwd="$(pwd -P 2>/dev/null || pwd)"

_file_hash() {
  # portable content hash for change detection
  python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$1"
}

input="$(cat)"
# Empty / invalid JSON → silent no-op (never surface infra as lint).
file_path=""
exec 8< <(
  python3 -c '
import json
import os
import sys

try:
    d = json.load(sys.stdin)
except Exception:
    raise SystemExit(0)
if not isinstance(d, dict):
    raise SystemExit(0)
ti = d.get("tool_input")
if not isinstance(ti, dict):
    raise SystemExit(0)
value = ti.get("file_path")
if not isinstance(value, str) or "\0" in value:
    raise SystemExit(0)
sys.stdout.buffer.write(os.fsencode(value) + b"\0")
' <<<"$input" 2>/dev/null
)
if ! IFS= read -r -d '' file_path <&8; then
  exec 8<&-
  hook_debug "skip: no file_path in hook input"
  exit 0
fi
exec 8<&-

file_path_for_checks="$(
  python3 -c 'import sys; sys.stdout.write(sys.argv[1].strip())' "$file_path" 2>/dev/null
)" || {
  hook_debug "skip: could not read the edited path"
  exit 0
}
case "$file_path_for_checks" in
  *.cpp | *.cc | *.cxx | *.c++ | *.hpp | *.hh | *.hxx | *.h | *.ipp | *.tpp | *.cppm | *.ixx) ;;
  *)
    hook_debug "skip: not a C++ source or header file ($file_path_for_checks)"
    exit 0
    ;;
esac
if [[ ! -f "$file_path" ]]; then
  hook_debug "skip: file does not exist ($file_path)"
  exit 0
fi

abs=""
abs_dir=""
exec 9< <(
  python3 - "$file_path" <<'PY' 2>/dev/null
import os
import sys
from pathlib import Path

try:
    resolved = Path(sys.argv[1]).resolve(strict=True)
except (OSError, RuntimeError):
    raise SystemExit(1)
sys.stdout.buffer.write(os.fsencode(resolved) + b"\0")
sys.stdout.buffer.write(os.fsencode(resolved.parent) + b"\0")
PY
)
if ! IFS= read -r -d '' abs <&9; then
  exec 9<&-
  hook_debug "skip: could not resolve $file_path"
  exit 0
fi
if ! IFS= read -r -d '' abs_dir <&9; then
  exec 9<&-
  hook_debug "skip: could not resolve $file_path"
  exit 0
fi
exec 9<&-
repo=""
repo_candidate=""
if repo_candidate="$("$git_cmd" -C "$abs_dir" rev-parse --show-toplevel 2>/dev/null)"; then
  repo="$repo_candidate"
fi
if [[ -z "$repo" ]]; then
  if [[ "$hook_cwd" == "/" || "$abs" == "$hook_cwd" || "$abs" == "$hook_cwd/"* ]]; then
    repo="$hook_cwd"
  else
    # Git identity is unknown and the edit is outside this hook invocation's
    # project. Never let an external edit report on the current repository.
    hook_debug "skip: path outside project ($abs)"
    exit 0
  fi
fi

# Record before opt-in or gate work. Stop is eligible after any real C++
# edit, while ledger failures remain advisory and cannot block PostToolUse.
if [[ -f "$ledger" ]]; then
  printf '%s' "$input" | python3 "$ledger" record "$repo" >/dev/null 2>&1 || true
fi

# opt_in exit 2 (tracked marker) → silent exit 0; never surface infra as lint.
state="$(bash "$here/opt_in.sh" "$repo" 2>/dev/null)" || {
  hook_debug "skip: opt-in marker .claude/writing-cpp-gate.local is tracked by git; refusing it"
  exit 0
}
if [[ "$state" != "enabled" ]]; then
  hook_debug "skip: not opted in (marker .claude/writing-cpp-gate.local missing)"
  exit 0
fi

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
  h0="$(_file_hash "$abs")"
  clang-format -i --style=file --fallback-style=none "$abs" >/dev/null 2>&1 || true
  h1="$(_file_hash "$abs")"
  if [[ "$h0" != "$h1" ]]; then
    applied="clang-format -i --style=file (scoped to this file only)"
  fi
fi

# --- Remaining diagnostics (read-only, scoped to this file): the clang-format check and
# clang-tidy at the project's resolved rules. Never auto-fixed, never builds, never runs tests.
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
lines: list[str] = ["writing-cpp gate (clang-format + clang-tidy):"]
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
