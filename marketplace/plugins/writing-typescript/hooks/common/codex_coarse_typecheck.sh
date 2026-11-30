#!/usr/bin/env bash
# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/codex_coarse.sh.tmpl
# Regenerate with: make hooks
# Codex Stop adapter: translate the shared Claude-shaped advisory to Codex JSON.
# Every adapter failure is advisory and therefore fails open without output.
set -euo pipefail
trap 'exit 0' ERR
exec 2>/dev/null

here="$(cd "$(dirname "$0")" && pwd)"
plugin_root="${CLAUDE_PLUGIN_ROOT:-${WRITING_TYPESCRIPT_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}}"
export CLAUDE_PLUGIN_ROOT="$plugin_root"
export WRITING_TYPESCRIPT_HOOK_HOST=codex
python_bin="${WRITING_TYPESCRIPT_PYTHON:-python3}"
coarse="${WRITING_TYPESCRIPT_COARSE_BODY:-$here/coarse_typecheck.sh}"
"$python_bin" --version >/dev/null 2>&1
[[ -f "$coarse" ]]
input_file="$(mktemp)"
trap 'rm -f "$input_file"' EXIT
cat >"$input_file"
out="$(bash "$coarse" <"$input_file" 2>/dev/null)"
[[ -n "$out" ]] || exit 0
"$python_bin" - "$out" <<'PY'
import json
import sys

try:
    child = json.loads(sys.argv[1])
    output = child.get("hookSpecificOutput", {})
    context = output.get("additionalContext")
except (AttributeError, json.JSONDecodeError, TypeError):
    raise SystemExit(0)
if isinstance(context, str) and context.strip():
    print(json.dumps({"systemMessage": context}))
PY
exit 0
