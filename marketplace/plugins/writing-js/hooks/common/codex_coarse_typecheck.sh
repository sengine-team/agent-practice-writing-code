#!/usr/bin/env bash
# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/codex_coarse.sh.tmpl
# Regenerate with: just hooks
# Codex Stop adapter: translate the shared Claude-shaped advisory to Codex JSON.
# Every adapter failure is advisory and therefore fails open without output.
set -euo pipefail
trap 'exit 0' ERR
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_lib.sh
source "$here/hook_lib.sh" 2>/dev/null
hook_adapter_init codex COARSE_BODY coarse_typecheck.sh
python_bin="$hook_python"
input_file=""
trap hook_tmp_cleanup EXIT
hook_tmp_new input_file
cat >"$input_file"
out="$(bash "$hook_body" <"$input_file")"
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
