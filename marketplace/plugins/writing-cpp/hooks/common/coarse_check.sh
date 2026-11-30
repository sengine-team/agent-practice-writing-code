#!/usr/bin/env bash
# coarse_check.sh — Claude Stop advisory: run the project's print-mode lint:
# line as-is. Stop adds no path args. Always exits 0.
# Opt-in: same marker as post_edit. Silence = unknown, not green.
#
# Infra-unknown (silent): a tool the lint line starts with is not on PATH.
# Do not surface "command not found" as lint findings. The generic C++ lint
# line chains configure, build and tidy with &&, so every step's tool must exist,
# and it also needs ninja, clang++ and clang-tidy, which it names only as options.
# A known C++ tool counts only when it answers --version (run-clang-tidy: --help),
# the same probe the resolver uses: a mise shim can be on PATH and still fail.
# When print mode notes there is no CMakeLists.txt at the root (the CMake project
# sits in a subdirectory), the generic line cannot configure: stay silent.
# make lint / just lint: always attempt (project owns the recipe), but `just lint`
# needs `just` on PATH. The resolver only prints a just line when it is there, so a
# missing `just` here means the environment changed: stay silent.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
plugin_root="${CLAUDE_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}"
gate="${WRITING_CPP_GATE_RESOLVER:-$plugin_root/skills/writing-cpp/resolve_gate.sh}"
ledger="${WRITING_CPP_TOUCH_LEDGER:-$here/cpp_touch_ledger.py}"
input="$(cat)"
git_cmd="${WRITING_CPP_GIT:-git}"
hook_cwd="$(pwd -P 2>/dev/null || pwd)"

# Stop runs with project cwd; prefer git root.
repo=""
repo_candidate=""
if repo_candidate="$("$git_cmd" rev-parse --show-toplevel 2>/dev/null)"; then
  repo="$repo_candidate"
fi
[[ -z "$repo" ]] && repo="$hook_cwd"
[[ -d "$repo" ]] || exit 0

# Consume the one-shot marker before any opt-in, resolver, availability, or
# project command work. Unknown ledger state must never run the expensive gate.
[[ -f "$ledger" ]] || exit 0
printf '%s' "$input" | python3 "$ledger" consume "$repo" >/dev/null 2>&1 || exit 0

state="$(bash "$here/opt_in.sh" "$repo" 2>/dev/null)" || exit 0
[[ "$state" == "enabled" ]] || exit 0

print_out="$(bash "$gate" "$repo" 2>/dev/null)" || exit 0
# First lint: line; strip label + leading spaces.
lint_line="$(
  printf '%s\n' "$print_out" | sed -n 's/^lint:[[:space:]]*//p' | head -n 1
)"
lint_line="${lint_line%%#*}" # drop trailing comments from print mode
lint_line="$(printf '%s' "$lint_line" | sed 's/[[:space:]]*$//')"
[[ -n "$lint_line" ]] || exit 0

# The generic defaults assume a CMake project at the root. Without one, cmake would
# only report its own missing-CMakeLists.txt error, which is not a lint finding.
if printf '%s\n' "$print_out" | grep -q '^note: no CMakeLists.txt at the root'; then
  exit 0
fi
generic=""
if printf '%s\n' "$print_out" | grep -qx 'source: cmake'; then
  generic="yes"
fi

# --- Recognized-checker availability (no hook-driven install/fetch) ---
# make *, just *: project owns the recipe — always attempt (just needs `just`).
# Anything else: the first word of every &&-joined step must be on PATH or be an
# executable inside the repo. Silence = unknown.

# A known C++ tool must answer its probe; any other command only needs to be found.
# Only these names are probed: running an unknown command with --version could run it.
_tool_runs() {
  local tool="$1" flag="--version"
  case "$tool" in
    run-clang-tidy) flag="--help" ;;
    cmake | ctest | ninja | clang++ | clang-tidy | clang-format) ;;
    *)
      command -v "$tool" >/dev/null 2>&1 && return 0
      [[ -x "$repo/$tool" ]]
      return
      ;;
  esac
  command -v "$tool" >/dev/null 2>&1 || return 1
  if command -v timeout >/dev/null 2>&1; then
    timeout 20 "$tool" "$flag" >/dev/null 2>&1
  else
    "$tool" "$flag" >/dev/null 2>&1
  fi
}

_lint_tool_available() {
  local line="$1"
  case "$line" in
    make | make\ *)
      return 0
      ;;
    just | just\ *)
      command -v just >/dev/null 2>&1
      return
      ;;
  esac

  local rest="$line" step tool
  while [[ -n "$rest" ]]; do
    step="${rest%%&&*}"
    if [[ "$step" == "$rest" ]]; then
      rest=""
    else
      rest="${rest#*&&}"
    fi
    read -r tool _ <<<"$step"
    [[ -n "$tool" ]] || return 1
    _tool_runs "$tool" || return 1
  done
  if [[ -n "$generic" ]]; then
    for tool in ninja clang++ clang-tidy; do
      _tool_runs "$tool" || return 1
    done
  fi
  return 0
}

if ! _lint_tool_available "$lint_line"; then
  exit 0
fi

rc=0
# Run as-is at repo root. Stop inserts no path arguments; project-owned
# recipes may add their own. Capture all output for advisory.
out="$(
  cd "$repo" && bash -c "$lint_line" 2>&1
)" || rc=$?

[[ "$rc" -eq 0 ]] && exit 0

# Truncate huge lint floods for the hook payload.
max=8000
if ((${#out} > max)); then
  out="${out:0:max}
… (truncated; re-run project lint for full output)"
fi

python3 - "$lint_line" "$rc" "$out" <<'PY'
import json
import sys

cmd, rc_s, out = sys.argv[1], sys.argv[2], sys.argv[3]
ctx = (
    "writing-cpp coarse lint (advisory Stop):\n"
    f"command: {cmd}\n"
    f"exit: {rc_s}\n"
    f"{out.rstrip()}\n"
    "Hooks never satisfy DONE. Fix lint findings or re-run the project gate "
    "(clang-format check + strict build + clang-tidy + ctest). Silence or "
    "no-op is unknown, not green."
)
print(
    json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "Stop",
                "additionalContext": ctx,
            }
        }
    )
)
PY
exit 0
