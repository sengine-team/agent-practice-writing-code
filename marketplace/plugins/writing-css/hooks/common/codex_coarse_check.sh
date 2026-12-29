#!/usr/bin/env bash
set -euo pipefail
# An advisory hook never blocks the host, but it says when it broke.
trap 'printf "writing-css hook: %s stopped at line %d (exit %d)\n" "${0##*/}" "$LINENO" "$?" >&2; exit 0' ERR
here="$(cd "$(dirname "$0")" && pwd)"
input_file="$(mktemp)"
trap 'rm -f "$input_file"; exit 0' EXIT
cat >"$input_file"
out="$(bash "$here/coarse_check.sh" <"$input_file")"
[[ -n "$out" ]] || exit 0
python3 -c '
import json, sys
try:
    child = json.loads(sys.argv[1])
    context = child.get("hookSpecificOutput", {}).get("additionalContext")
except (AttributeError, json.JSONDecodeError, TypeError, IndexError):
    raise SystemExit(0)
if isinstance(context, str) and context.strip():
    print(json.dumps({"systemMessage": context}))
' "$out"
exit 0
