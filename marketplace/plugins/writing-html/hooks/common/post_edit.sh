#!/usr/bin/env bash
# Advisory PostToolUse: fast markup checks. Always exits 0.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
status=0
python3 -I "$here/html_fast_check.py" --post-hook || status=$?
if [[ "${WRITING_HTML_HOOK_DEBUG:-}" == "1" && "$status" -ne 0 ]]; then
	printf 'writing-html hook: post body exited %d\n' "$status" >&2 || exit 0
fi
exit 0
