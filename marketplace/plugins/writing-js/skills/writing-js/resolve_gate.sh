#!/usr/bin/env bash
# resolve_gate.sh — print or run the writing-js gate.
#   resolve_gate.sh <dir>
#   resolve_gate.sh --run <dir>
#   resolve_gate.sh --run-file <file>
#   resolve_gate.sh --lint-file <file>
#   resolve_gate.sh --lint <dir>
#   resolve_gate.sh --typecheck <dir>
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
gate_py="$here/js_gate.py"

usage() {
  echo "usage: resolve_gate.sh [--run|--lint|--typecheck] <dir> | --run-file|--lint-file <file>" >&2
  exit 2
}

if [[ "${1:-}" == "--run-file" || "${1:-}" == "--lint-file" ]]; then
  file="${2:-}"
  [[ -n "$file" ]] || usage
  exec python3 "$gate_py" "$1" "$file"
fi

mode="print"
dir="${1:-}"
if [[ "${1:-}" == "--run" || "${1:-}" == "--lint" || "${1:-}" == "--typecheck" ]]; then
  mode="${1#--}"
  dir="${2:-}"
fi
[[ -n "$dir" ]] || usage
[[ -d "$dir" ]] || {
  echo "resolve_gate.sh: no such directory: $dir" >&2
  exit 2
}
root="$(cd "$dir" && pwd)"

if [[ "$mode" != "print" ]]; then
  exec python3 "$gate_py" "--${mode}" "$root"
fi

quote() {
  python3 -c 'import shlex,sys; print(shlex.quote(sys.argv[1]), end="")' "$1"
}

resolver="$(quote "$here/resolve_gate.sh")"
root_q="$(quote "$root")"

echo "root: $root"
if [[ -f "$root/package.json" ]] && command -v node >/dev/null 2>&1; then
  if python3 - "$root/package.json" <<'PY'
import json, sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
scripts = data.get("scripts") if isinstance(data, dict) else None
raise SystemExit(0 if isinstance(scripts, dict) and {"lint", "test"} <= set(scripts) else 1)
PY
  then
    echo "lint: npm run lint"
    echo "typecheck: npm run typecheck"
    echo "test: npm test"
    exit 0
  fi
fi

echo "lint: bash $resolver --lint $root_q"
echo "note: lint runs oxlint with the writing-js rules"
if python3 - "$root" <<'PY'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
for name in ("jsconfig.json", "tsconfig.json"):
    path = root / name
    if not path.is_file():
        continue
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        continue
    options = data.get("compilerOptions") if isinstance(data, dict) else None
    if isinstance(options, dict) and options.get("checkJs") is True:
        raise SystemExit(0)
raise SystemExit(1)
PY
then
  echo "typecheck: bash $resolver --typecheck $root_q"
  echo "note: typecheck runs oxlint, node --check, and tsc --allowJs --checkJs --noEmit"
else
  echo "typecheck: bash $resolver --typecheck $root_q"
  echo "note: typecheck runs oxlint and node --check"
fi
echo "test: node --test"
echo "note: no project gate found; using defaults"
exit 0
