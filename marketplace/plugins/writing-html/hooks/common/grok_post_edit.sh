#!/usr/bin/env bash
# Map Grok camelCase edit events onto the HTML PostToolUse body.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
event="$(mktemp)"
trap 'rm -f "$event"' EXIT
cat >"$event"
mapped="$(
	python3 -I - "$event" <<'PY'
import json
import sys
from pathlib import Path

try:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
except json.JSONDecodeError:
    raise SystemExit(0)
if not isinstance(data, dict):
    raise SystemExit(0)
tool = data.get("toolInput", data.get("tool_input", {}))
if not isinstance(tool, dict):
    raise SystemExit(0)
path = None
for key in ("file_path", "filePath", "path", "targetFile", "target_file"):
    value = tool.get(key)
    if isinstance(value, str) and value:
        path = value
        break
if path is None:
    raise SystemExit(0)
print(json.dumps({"tool_input": {"file_path": path}}))
PY
)" || {
	printf 'writing-html hook: the edit event could not be read (exit %d)\n' "$?" >&2
	exit 0
}
[[ -n "${mapped}" ]] || exit 0
# Advisory hook: a failed body must not block the host.
printf '%s' "$mapped" | bash "$here/post_edit.sh" ||
	printf 'writing-html hook: post_edit.sh exited %d; the file was not checked\n' "$?" >&2
exit 0
