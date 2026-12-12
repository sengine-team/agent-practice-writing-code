#!/usr/bin/env bash
set -euo pipefail
if ! command -v python3 >/dev/null 2>&1; then
  printf '%s\n' 'resolve_gate.sh: Python 3.11+ is required' >&2
  exit 2
fi
if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  printf '%s\n' 'resolve_gate.sh: Python 3.11+ is required' >&2
  exit 2
fi
script_path="${BASH_SOURCE[0]}"
case "$script_path" in
  */*) script_dir="$(cd -- "${script_path%/*}" && pwd)" ;;
  *) script_dir="$PWD" ;;
esac
exec python3 -I "$script_dir/css_gate.py" "$@"
