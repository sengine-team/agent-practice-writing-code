#!/usr/bin/env bash
# HTML gate launcher. Keep this file unlike the other language resolvers.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
command -v python3 >/dev/null 2>&1 || {
	printf '%s\n' 'resolve_gate.sh: Python 3.12+ is required' >&2
	exit 2
}
python3 -I -c 'import sys; raise SystemExit(0 if sys.version_info[:2] >= (3, 12) else 2)' || {
	printf '%s\n' 'resolve_gate.sh: Python 3.12+ is required' >&2
	exit 2
}
exec python3 -I "$here/launch_gate.py" "$@"
