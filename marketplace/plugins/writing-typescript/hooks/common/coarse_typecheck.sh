#!/usr/bin/env bash
# Advisory Stop check. Consume one eligible TypeScript edit, then run only the
# resolver's print-mode typecheck command. Always exits zero.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
plugin_root="${CLAUDE_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}"
gate="${WRITING_TYPESCRIPT_GATE_RESOLVER:-$plugin_root/skills/writing-typescript/resolve_gate.sh}"
ledger="${WRITING_TYPESCRIPT_TOUCH_LEDGER:-$here/ts_touch_ledger.py}"
input="$(cat)"
repo="$(git rev-parse --show-toplevel 2>/dev/null)" || repo="$(pwd -P)"
[[ -d "$repo" && -f "$ledger" ]] || exit 0
touch_path="$(printf '%s' "$input" | python3 "$ledger" consume "$repo" 2>/dev/null)" || exit 0
[[ -n "$touch_path" ]] || exit 0
state="$(bash "$here/opt_in.sh" "$repo" 2>/dev/null)" || exit 0
[[ "$state" == enabled ]] || exit 0
printed="$(bash "$gate" "$touch_path" 2>/dev/null)" || exit 0
resolved_root="$(printf '%s\n' "$printed" | sed -n 's/^root:[[:space:]]*//p' | head -n 1)"
[[ -d "$resolved_root" ]] || exit 0
resolved_root="$(cd "$resolved_root" && pwd -P)"
case "$resolved_root" in "$repo"|"$repo"/*) ;; *) exit 0 ;; esac
command="$(printf '%s\n' "$printed" | sed -n 's/^typecheck:[[:space:]]*//p' | head -n 1)"
command="${command%%#*}"
command="$(printf '%s' "$command" | sed 's/[[:space:]]*$//')"
[[ -n "$command" ]] || exit 0

# Never let the hook install or fetch dependencies. Recognized local commands
# require their package-local executable. Make, just and other discovered runners remain
# project-owned; `just` and any other runner must be on PATH.
case "$command" in
  make|make\ *) ;;
  just|just\ *) command -v just >/dev/null 2>&1 || exit 0 ;;
  pnpm\ run\ *|npm\ run\ *|yarn\ run\ *|bun\ run\ *) ;;
  ./node_modules/.bin/tsc|./node_modules/.bin/tsc\ *) [[ -x "$resolved_root/node_modules/.bin/tsc" ]] || exit 0 ;;
  *)
    # A runner or script found by gate discovery (mise, task, an explicit [gate] command, a
    # ./scripts/ file): project-owned, so run it only when its executable can start.
    first="${command%% *}"
    command -v "$first" >/dev/null 2>&1 || [[ -x "$resolved_root/$first" ]] || exit 0
    ;;
esac
rc=0
out="$(cd "$resolved_root" && bash -c "$command" 2>&1)" || rc=$?
[[ "$rc" -ne 0 ]] || exit 0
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
