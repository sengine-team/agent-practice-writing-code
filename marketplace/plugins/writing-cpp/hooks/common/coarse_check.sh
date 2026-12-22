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
# shellcheck source=hook_lib.sh
source "$here/hook_lib.sh" || exit 0
gate="${WRITING_CPP_GATE_RESOLVER:-$hook_plugin_root/skills/writing-cpp/resolve_gate.sh}"
hook_stop_prepare
repo="$hook_repo"
hook_stop_resolve "$gate" lint
lint_line="$hook_line"
print_out="$hook_print_out"

# The generic defaults assume a CMake project at the root. Without one, cmake would
# only report its own missing-CMakeLists.txt error, which is not a lint finding.
if printf '%s\n' "$print_out" | grep -q '^note: no CMakeLists.txt at the root'; then
  hook_debug "skip: print mode notes no CMakeLists.txt at the root"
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
  hook_debug "skip: a tool for '${lint_line}' is not available"
  exit 0
fi

supp_script="$hook_plugin_root/skills/writing-cpp/check_suppressions.sh"
supp_rc=0
supp_out=""
if [[ -f "$supp_script" ]] &&
  command -v rg >/dev/null 2>&1 &&
  rg --pcre2-version >/dev/null 2>&1 &&
  "$hook_git" -C "$repo" rev-parse --verify --quiet 'HEAD^{commit}' >/dev/null 2>&1; then
  supp_out="$(cd "$repo" && bash "$supp_script" --changed-since HEAD . 2>/dev/null)" || supp_rc=$?
fi

if [[ "$supp_rc" -ne 1 ]]; then
  hook_stop_emit lint "lint findings" "clang-format check + strict build + clang-tidy + ctest"
fi

lint_rc=0
lint_out="$(cd "$repo" && bash -c "$lint_line" 2>&1)" || lint_rc=$?
hook_debug "ran: lint exit=$lint_rc suppressions exit=$supp_rc; emitting advisory"
python3 - "$lint_line" "$lint_rc" "$lint_out" "$supp_out" <<'PY'
import json
import sys

cmd, lint_rc_s, lint_out, supp_out = sys.argv[1:5]
parts = [f"writing-cpp coarse lint (advisory Stop):", f"command: {cmd}", f"exit: {lint_rc_s}"]
if int(lint_rc_s) != 0 and lint_out.strip():
    parts.append(lint_out.rstrip()[:6000])
parts.append("check_suppressions.sh --changed-since HEAD findings:")
parts.append(supp_out.rstrip()[:2000])
parts.append(
    "Hooks never satisfy DONE. Fix lint and suppression findings or re-run the project gate "
    "(clang-format check + strict build + clang-tidy + ctest). Silence or no-op is unknown, not green."
)
print(
    json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "Stop",
                "additionalContext": "\n".join(parts),
            }
        }
    )
)
PY
exit 0
