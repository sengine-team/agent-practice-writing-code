#!/usr/bin/env bash
# Advisory Stop check. Consume one eligible TypeScript edit, then run only the
# resolver's print-mode typecheck command. Always exits zero.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
if [[ -f "$here/hook_debug.sh" ]]; then
  # shellcheck source=hook_debug.sh
  source "$here/hook_debug.sh"
else
  hook_debug() { return 0; }
fi
plugin_root="${CLAUDE_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}"
gate="${WRITING_TYPESCRIPT_GATE_RESOLVER:-$plugin_root/skills/writing-typescript/resolve_gate.sh}"
ledger="${WRITING_TYPESCRIPT_TOUCH_LEDGER:-$here/ts_touch_ledger.py}"
input="$(cat)"
repo="$(git rev-parse --show-toplevel 2>/dev/null)" || repo="$(pwd -P)"
if [[ ! -d "$repo" || ! -f "$ledger" ]]; then
  hook_debug "skip: project directory or touch ledger is missing ($repo, $ledger)"
  exit 0
fi
touch_path="$(printf '%s' "$input" | python3 "$ledger" consume "$repo" 2>/dev/null)" || {
  hook_debug "skip: no edit record to consume for this session"
  exit 0
}
if [[ -z "$touch_path" ]]; then
  hook_debug "skip: the edit record names no path"
  exit 0
fi
state="$(bash "$here/opt_in.sh" "$repo" 2>/dev/null)" || {
  hook_debug "skip: opt-in marker .claude/writing-typescript-gate.local is tracked by git; refusing it"
  exit 0
}
if [[ "$state" != enabled ]]; then
  hook_debug "skip: not opted in (marker .claude/writing-typescript-gate.local missing)"
  exit 0
fi
printed="$(bash "$gate" "$touch_path" 2>/dev/null)" || {
  hook_debug "skip: gate resolver could not print the gate for $touch_path"
  exit 0
}
resolved_root="$(printf '%s\n' "$printed" | sed -n 's/^root:[[:space:]]*//p' | head -n 1)"
if [[ ! -d "$resolved_root" ]]; then
  hook_debug "skip: resolver printed no usable root"
  exit 0
fi
resolved_root="$(cd "$resolved_root" && pwd -P)"
case "$resolved_root" in
  "$repo"|"$repo"/*) ;;
  *)
    hook_debug "skip: resolved root $resolved_root is outside project $repo"
    exit 0
    ;;
esac
command="$(printf '%s\n' "$printed" | sed -n 's/^typecheck:[[:space:]]*//p' | head -n 1)"
command="${command%%#*}"
command="$(printf '%s' "$command" | sed 's/[[:space:]]*$//')"
if [[ -z "$command" ]]; then
  hook_debug "skip: resolver printed no typecheck: line"
  exit 0
fi

# Never let the hook install or fetch dependencies. Recognized local commands
# require their package-local executable. Make, just and other discovered runners remain
# project-owned; `just` and any other runner must be on PATH.
case "$command" in
  make|make\ *) ;;
  just|just\ *)
    if ! command -v just >/dev/null 2>&1; then
      hook_debug "skip: just is not on PATH"
      exit 0
    fi
    ;;
  pnpm\ run\ *|npm\ run\ *|yarn\ run\ *|bun\ run\ *) ;;
  ./node_modules/.bin/tsc|./node_modules/.bin/tsc\ *)
    if [[ ! -x "$resolved_root/node_modules/.bin/tsc" ]]; then
      hook_debug "skip: node_modules/.bin/tsc is not installed"
      exit 0
    fi
    ;;
  *)
    # A runner or script found by gate discovery (mise, task, an explicit [gate] command, a
    # ./scripts/ file): project-owned, so run it only when its executable can start.
    first="${command%% *}"
    if ! command -v "$first" >/dev/null 2>&1 && [[ ! -x "$resolved_root/$first" ]]; then
      hook_debug "skip: $first cannot start"
      exit 0
    fi
    ;;
esac
rc=0
out="$(cd "$resolved_root" && bash -c "$command" 2>&1)" || rc=$?
if [[ "$rc" -eq 0 ]]; then
  hook_debug "skip: ${command} passed (exit 0)"
  exit 0
fi
hook_debug "ran: ${command} exited $rc; emitting advisory"
out="${out:0:8000}"
python3 - "$command" "$rc" "$out" <<'PY'
import json
import sys

command, status, output = sys.argv[1:]
context = (
    "writing-typescript coarse type-check (advisory Stop):\n"
    f"command: {command}\nexit: {status}\n{output.rstrip()}\n"
    "Hooks never satisfy DONE. Run lint + type-check + scoped tests. "
    "Hook silence is unknown, not green."
)
print(json.dumps({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": context}}))
PY
exit 0
