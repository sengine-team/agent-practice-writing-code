#!/usr/bin/env bash
# Advisory PostToolUse: fast markup checks. Always exits 0.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
status=0
python3 -I "$here/html_fast_check.py" --post-hook || status=$?
if [[ "$status" -ne 0 ]]; then
	printf 'writing-html hook: html_fast_check.py exited %d; the file was not checked\n' "$status" >&2
fi
exit 0
