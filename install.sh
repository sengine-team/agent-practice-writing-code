#!/bin/sh
set -eu

if ! command -v python3 >/dev/null 2>&1 ||
	! python3 -B -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
	echo "install.sh requires Python 3.12 or newer" >&2
	exit 1
fi
exec python3 -B "$(dirname "$0")/scripts/install.py" "$@"
