#!/usr/bin/env bash
set -euo pipefail

if ! command -v python3 >/dev/null 2>&1; then
	printf '%s\n' 'resolve_gate.sh: Python 3.11+ is required' >&2
	exit 2
fi
script_path="${BASH_SOURCE[0]}"
case "$script_path" in
*/*) script_dir="$(cd -- "${script_path%/*}" && pwd)" ;;
*) script_dir="$PWD" ;;
esac
if ! python3 -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 2)'; then
	printf '%s\n' 'resolve_gate.sh: Python 3.11+ is required' >&2
	exit 2
fi
exec python3 -I "$script_dir/posix_gate.py" "$@"
