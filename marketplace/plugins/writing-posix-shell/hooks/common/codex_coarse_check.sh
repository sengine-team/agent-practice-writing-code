#!/usr/bin/env bash
# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/codex_coarse.sh.tmpl
# Regenerate with: just hooks
# Codex Stop adapter: translate the shared Claude-shaped advisory to Codex JSON.
# Every adapter failure is advisory and therefore fails open without output.
set -euo pipefail
trap 'exit 0' ERR
if [[ "${WRITING_POSIX_SHELL_HOOK_DEBUG:-}" != "1" ]]; then
  exec 2>/dev/null
fi

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_debug.sh
if [[ -f "$here/hook_debug.sh" ]]; then source "$here/hook_debug.sh"; else hook_debug() { return 0; }; fi
plugin_root="${CLAUDE_PLUGIN_ROOT:-${WRITING_POSIX_SHELL_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}}"
export CLAUDE_PLUGIN_ROOT="$plugin_root"
export WRITING_POSIX_SHELL_HOOK_HOST=codex
python_bin="${WRITING_POSIX_SHELL_PYTHON:-python3}"
coarse="${WRITING_POSIX_SHELL_COARSE_BODY:-$here/coarse_check.sh}"
"$python_bin" --version >/dev/null 2>&1
[[ -f "$coarse" ]]
input_file="$(mktemp)"
trap 'rm -f "$input_file"' EXIT
cat >"$input_file"
out="$(bash "$coarse" <"$input_file")"
if [[ -z "$out" ]]; then
  hook_debug "skip: end-of-turn body produced no advisory"
  exit 0
fi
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
