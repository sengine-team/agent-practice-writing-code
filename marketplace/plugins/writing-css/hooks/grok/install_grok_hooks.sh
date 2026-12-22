#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
plugin_root="$(cd "$here/../.." && pwd)"
hooks_dir="${GROK_HOME:-$HOME/.grok}/hooks"
uninstall=0
name="writing-css-gate.json"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --plugin-root)
      [[ $# -ge 2 ]] || { echo "missing value for --plugin-root" >&2; exit 2; }
      plugin_root="$(cd "$2" && pwd)"
      shift 2
      ;;
    --hooks-dir)
      [[ $# -ge 2 ]] || { echo "missing value for --hooks-dir" >&2; exit 2; }
      hooks_dir="$2"
      shift 2
      ;;
    --uninstall) uninstall=1; shift ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done
template="$here/writing-css-gate.json"
target="$hooks_dir/$name"
if [[ "$uninstall" -eq 1 ]]; then
  rm -f "$target"
  echo "uninstalled $target"
  exit 0
fi
mkdir -p "$hooks_dir"
python3 - "$template" "$target" "$plugin_root" <<'PY'
import json
import shlex
import sys
from pathlib import Path

template, target, root = sys.argv[1:]
quoted = shlex.quote(root)
data = json.loads(Path(template).read_text(encoding="utf-8"))

def replace(value: object, *, inside_command: bool = False) -> object:
    if isinstance(value, str):
        replacement = quoted if inside_command else root
        return value.replace("__PLUGIN_ROOT__", replacement)
    if isinstance(value, list):
        return [replace(item, inside_command=inside_command) for item in value]
    if isinstance(value, dict):
        return {
            key: replace(item, inside_command=inside_command or key == "command")
            for key, item in value.items()
        }
    return value

Path(target).write_text(json.dumps(replace(data), indent=2) + "\n", encoding="utf-8")
PY
echo "installed $target"
