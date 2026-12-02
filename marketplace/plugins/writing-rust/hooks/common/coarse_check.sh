#!/usr/bin/env bash
# coarse_check.sh — Claude Stop advisory: run the project's print-mode lint:
# line as-is. Stop adds no path args. Always exits 0.
# Opt-in: same marker as post_edit. Silence = unknown, not green.
#
# Infra-unknown (silent): cargo executable not present for cargo-class
# recipes. Do not surface "Failed to spawn" as lint findings.
# make lint / just lint: always attempt (project owns the recipe), but `just lint`
# needs `just` on PATH. The resolver only prints a just line when it is there, so a
# missing `just` here means the environment changed: stay silent.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_debug.sh
if [[ -f "$here/hook_debug.sh" ]]; then source "$here/hook_debug.sh"; else hook_debug() { return 0; }; fi
plugin_root="${CLAUDE_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}"
gate="${WRITING_RUST_GATE_RESOLVER:-$plugin_root/skills/writing-rust/resolve_gate.sh}"
ledger="${WRITING_RUST_TOUCH_LEDGER:-$here/rust_touch_ledger.py}"
input="$(cat)"
git_cmd="${WRITING_RUST_GIT:-git}"
hook_cwd="$(pwd -P 2>/dev/null || pwd)"

# Stop runs with project cwd; prefer git root.
repo=""
repo_candidate=""
if repo_candidate="$("$git_cmd" rev-parse --show-toplevel 2>/dev/null)"; then
  repo="$repo_candidate"
fi
[[ -z "$repo" ]] && repo="$hook_cwd"
if [[ ! -d "$repo" ]]; then
  hook_debug "skip: project directory $repo does not exist"
  exit 0
fi

# Consume the one-shot marker before any opt-in, resolver, availability, or
# project command work. Unknown ledger state must never run the expensive gate.
if [[ ! -f "$ledger" ]]; then
  hook_debug "skip: touch ledger $ledger is missing"
  exit 0
fi
if ! printf '%s' "$input" | python3 "$ledger" consume "$repo" >/dev/null 2>&1; then
  hook_debug "skip: no edit record to consume for this session"
  exit 0
fi

state="$(bash "$here/opt_in.sh" "$repo" 2>/dev/null)" || {
  hook_debug "skip: opt-in marker .claude/writing-rust-gate.local is tracked by git; refusing it"
  exit 0
}
if [[ "$state" != "enabled" ]]; then
  hook_debug "skip: not opted in (marker .claude/writing-rust-gate.local missing)"
  exit 0
fi

print_out="$(bash "$gate" "$repo" 2>/dev/null)" || {
  hook_debug "skip: gate resolver could not print the gate for $repo"
  exit 0
}
# First lint: line; strip label + leading spaces.
lint_line="$(
  printf '%s\n' "$print_out" | sed -n 's/^lint:[[:space:]]*//p' | head -n 1
)"
lint_line="${lint_line%%#*}" # drop trailing comments from print mode
lint_line="$(printf '%s' "$lint_line" | sed 's/[[:space:]]*$//')"
if [[ -z "$lint_line" ]]; then
  hook_debug "skip: resolver printed no lint: line"
  exit 0
fi

# --- Recognized-checker availability (no hook-driven install/fetch) ---
# make *, just *: project owns the recipe — always attempt (just needs `just`).
# cargo ...: require `cargo` on PATH.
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

  # First argv token is the lint runner.
  local tool="${line%% *}"
  [[ -n "$tool" ]] || return 1

  case "$tool" in
    cargo) ;;
    *)
      # A project runner or script found by gate discovery (mise, task, an explicit [gate]
      # command, a ./scripts/ file): the project owns the recipe, so attempt it, but only
      # when its executable can start. Silence = unknown.
      command -v "$tool" >/dev/null 2>&1 && return 0
      [[ -x "$repo/$tool" ]]
      return
      ;;
  esac

  command -v cargo >/dev/null 2>&1
}

if ! _lint_tool_available "$lint_line"; then
  hook_debug "skip: the tool for '${lint_line}' is not available"
  exit 0
fi

rc=0
# Run as-is at repo root. Stop inserts no path arguments; project-owned
# recipes may add their own. Capture all output for advisory.
out="$(
  cd "$repo" && bash -c "$lint_line" 2>&1
)" || rc=$?

if [[ "$rc" -eq 0 ]]; then
  hook_debug "skip: ${lint_line} passed (exit 0)"
  exit 0
fi
hook_debug "ran: ${lint_line} exited $rc; emitting advisory"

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
    "writing-rust coarse lint (advisory Stop):\n"
    f"command: {cmd}\n"
    f"exit: {rc_s}\n"
    f"{out.rstrip()}\n"
    "Hooks never satisfy DONE. Fix lint findings or re-run the project gate "
    "(cargo fmt --check + clippy pedantic + scoped cargo test). Silence or "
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
