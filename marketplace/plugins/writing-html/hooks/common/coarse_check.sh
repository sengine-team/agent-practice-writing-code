#!/usr/bin/env bash
# Advisory Stop: run the HTML gate backstop. Always exits 0.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
plugin_root="$(cd "$here/../.." && pwd)"
gate="$plugin_root/skills/writing-html/resolve_gate.sh"
cat >/dev/null || printf 'writing-html hook: the event could not be read\n' >&2
repo="$(git rev-parse --show-toplevel 2>/dev/null || printf '%s' "$PWD")"
opt="$(bash "$here/opt_in.sh" "$repo")" || exit 0
if [[ "$opt" != "enabled" ]]; then
	exit 0
fi
status=0
out="$(bash "$gate" --run "$repo" 2>&1)" || status=$?
if [[ "$status" -eq 0 ]]; then
	exit 0
fi
advice_status=0
python3 -I - "$out" "$status" <<'PY' || advice_status=$?
import json
import sys

out, status = sys.argv[1], sys.argv[2]
message = (
    "writing-html Stop advisory (hooks never establish DONE):\n"
    f"gate exit {status}\n{out}"
)
json.dump(
    {
        "hookSpecificOutput": {
            "hookEventName": "Stop",
            "additionalContext": message,
        }
    },
    sys.stdout,
)
sys.stdout.write("\n")
PY
if [[ "$advice_status" -ne 0 ]]; then
	printf 'writing-html hook: the gate exited %d, but its advice could not be formatted (exit %d):\n%s\n' \
		"$status" "$advice_status" "$out" >&2
fi
exit 0
