#!/usr/bin/env bash
set -euo pipefail
# An advisory hook never blocks the host, but it says when it broke.
trap 'printf "writing-css hook: %s stopped at line %d (exit %d)\n" "${0##*/}" "$LINENO" "$?" >&2; exit 0' ERR
here="$(cd "$(dirname "$0")" && pwd)"
payload="$(
  python3 -c '
import json, sys
from pathlib import Path
try:
    data = json.loads(sys.stdin.read())
except json.JSONDecodeError:
    raise SystemExit(0)
if not isinstance(data, dict):
    raise SystemExit(0)
tool_input = data.get("toolInput", data.get("tool_input", {}))
if not isinstance(tool_input, dict):
    raise SystemExit(0)
path = None
for key in ("file_path", "filePath", "path", "target_file", "targetFile"):
    value = tool_input.get(key)
    if isinstance(value, str) and value:
        path = value
        break
if path is None:
    raise SystemExit(0)
out = {"tool_input": {"file_path": str(Path(path).expanduser())}}
session = data.get("sessionId", data.get("session_id"))
if isinstance(session, str):
    out["session_id"] = session
print(json.dumps(out))
'
)"
[[ -n "${payload:-}" ]] || exit 0
printf '%s' "$payload" | bash "$here/post_edit.sh"
exit 0
