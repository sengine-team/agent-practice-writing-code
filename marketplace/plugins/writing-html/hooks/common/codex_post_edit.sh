#!/usr/bin/env bash
# Map Codex apply_patch paths onto the HTML PostToolUse body.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
event="$(mktemp)"
trap 'rm -f "$event"' EXIT
cat >"$event"
python3 -I - "$here/post_edit.sh" "$event" <<'PY'
import json
import subprocess
import sys
from pathlib import Path

post = sys.argv[1]
try:
    data = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
except json.JSONDecodeError:
    raise SystemExit(0)
if not isinstance(data, dict):
    raise SystemExit(0)
tool = data.get("tool_input", data.get("toolInput", {}))
paths: list[str] = []
seen: set[str] = set()


def add(value: object) -> None:
    if isinstance(value, str) and value and value not in seen:
        seen.add(value)
        paths.append(value)


if isinstance(tool, dict):
    for key in ("file_path", "filePath", "path", "targetFile", "target_file"):
        add(tool.get(key))
    scans = [
        tool[key]
        for key in ("patch", "input", "command", "diff", "content")
        if isinstance(tool.get(key), str)
    ]
elif isinstance(tool, str):
    scans = [tool]
else:
    scans = []
for scan in scans:
    if not isinstance(scan, str):
        continue
    pending: str | None = None
    for line in scan.splitlines():
        if line.startswith(("*** Update File:", "*** Add File:")):
            if pending is not None:
                add(pending)
            pending = line.split(":", 1)[1].strip()
        elif line.startswith("*** Move to:") and pending is not None:
            pending = line.split(":", 1)[1].strip()
        elif line.startswith("*** Delete File:"):
            if pending is not None:
                add(pending)
                pending = None
    if pending is not None:
        add(pending)
contexts: list[str] = []
for path in paths:
    payload = json.dumps({"tool_input": {"file_path": path}})
    result = subprocess.run(
        ["bash", post],
        input=payload,
        check=False,
        capture_output=True,
        text=True,
    )
    sys.stderr.write(result.stderr)
    if not result.stdout.strip():
        continue
    try:
        parsed = json.loads(result.stdout)
        output = parsed.get("hookSpecificOutput", {})
        context = output.get("additionalContext", "")
    except (AttributeError, json.JSONDecodeError, TypeError):
        continue
    if isinstance(context, str) and context:
        contexts.append(context)
if contexts:
    json.dump({"systemMessage": "\n\n---\n\n".join(contexts)}, sys.stdout)
    sys.stdout.write("\n")
PY
exit 0
