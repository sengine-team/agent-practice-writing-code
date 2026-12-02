#!/usr/bin/env bash
# One eligible session touch permits only the read-only static backstop.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
# Debug mode keeps the Python body's stderr, which carries the reason lines.
if [[ "${WRITING_POSIX_SHELL_HOOK_DEBUG:-}" == "1" ]]; then
  python3 -I "$here/posix_shell_hooks.py" stop || true
else
  python3 -I "$here/posix_shell_hooks.py" stop 2>/dev/null || true
fi
