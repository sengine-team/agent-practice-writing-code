#!/usr/bin/env bash
# post_edit.sh — Claude PostToolUse body for writing-js.
# Always exits 0 (non-blocking). Advisory oxlint of one JS or HTML file.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_lib.sh
source "$here/hook_lib.sh" || exit 0
gate="$hook_plugin_root/skills/writing-js/resolve_gate.sh"

hook_path_owned() {
  case "$1" in
  *.js | *.mjs | *.cjs | *.html) return 0 ;;
  *) return 1 ;;
  esac
}
hook_not_owned="not a JavaScript or HTML file"
hook_post_prepare
abs="$hook_abs"

rc=0
out=""
out="$(bash "$gate" --lint-file "$abs" 2>&1)" || rc=$?
if [[ "$rc" -eq 2 ]]; then
  hook_debug "skip: gate could not run on $abs"
  exit 0
fi
if [[ "$rc" -ne 1 ]]; then
  hook_debug "skip: nothing to report (gate exit $rc)"
  exit 0
fi
hook_debug "ran: writing-js --lint-file exit=$rc; emitting advisory"

python3 - "$abs" "$out" <<'PY'
import json
import sys

abs_path, out = sys.argv[1:3]
lines = [
    "writing-js gate (oxlint):",
    f"Advisory diagnostics for {abs_path}:",
    out.rstrip(),
    "Hooks never satisfy DONE. Run the project gate "
    "(oxlint + node --check + optional tsc --checkJs + scoped tests). "
    "Hook silence or exit-2 is unknown, not green.",
]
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
