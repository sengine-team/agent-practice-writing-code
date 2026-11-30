#!/usr/bin/env bash
# One eligible session touch permits only the read-only static backstop.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
python3 -I "$here/posix_shell_hooks.py" stop 2>/dev/null || true
