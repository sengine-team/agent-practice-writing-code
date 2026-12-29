#!/usr/bin/env bash
set -euo pipefail
# An advisory hook never blocks the host, but it says when it broke.
trap 'printf "writing-css hook: %s stopped at line %d (exit %d)\n" "${0##*/}" "$LINENO" "$?" >&2; exit 0' ERR
here="$(cd "$(dirname "$0")" && pwd)"
input_file="$(mktemp)"
trap 'rm -f "$input_file"; exit 0' EXIT
cat >"$input_file"
python3 - "$here/post_edit.sh" "$input_file" <<'PY'
import json
import subprocess
import sys
from pathlib import Path

post = sys.argv[1]
raw = Path(sys.argv[2]).read_text(encoding="utf-8")
try:
    data = json.loads(raw)
except json.JSONDecodeError:
    raise SystemExit(0)
if not isinstance(data, dict):
    raise SystemExit(0)
tool_input = data.get("tool_input")
paths: list[str] = []
seen: set[str] = set()


def add(value: str) -> None:
    path = value.strip()
    if path and path not in seen:
        seen.add(path)
        paths.append(path)


if isinstance(tool_input, dict):
    file_path = tool_input.get("file_path")
    if isinstance(file_path, str):
        add(file_path)
    for key in ("patch", "input", "command", "diff", "content", "changes"):
        value = tool_input.get(key)
        if isinstance(value, str):
            for line in value.splitlines():
                if line.startswith("*** Update File:") or line.startswith(
                    "*** Add File:"
                ):
                    add(line.split(":", 1)[1])
                elif line.startswith("*** Move to:"):
                    add(line.split(":", 1)[1])
elif isinstance(tool_input, str):
    for line in tool_input.splitlines():
        if line.startswith("*** Update File:") or line.startswith("*** Add File:"):
            add(line.split(":", 1)[1])
        elif line.startswith("*** Move to:"):
            add(line.split(":", 1)[1])
session = data.get("session_id")
contexts: list[str] = []
for path in paths:
    payload = {"tool_input": {"file_path": path}}
    if isinstance(session, str):
        payload["session_id"] = session
    child = subprocess.run(
        ["bash", post],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=False,
    )
    sys.stderr.write(child.stderr)
    if not child.stdout.strip():
        continue
    try:
        parsed = json.loads(child.stdout)
        context = parsed.get("hookSpecificOutput", {}).get("additionalContext", "")
    except (AttributeError, json.JSONDecodeError, TypeError):
        continue
    if isinstance(context, str) and context:
        contexts.append(context)
if contexts:
    print(json.dumps({"systemMessage": "\n\n---\n\n".join(contexts)}))
PY
exit 0
