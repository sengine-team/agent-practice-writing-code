#!/usr/bin/env bash
# Advisory only; the Python body classifies paths before static inspection.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
python3 -I "$here/posix_shell_hooks.py" post 2>/dev/null || true
