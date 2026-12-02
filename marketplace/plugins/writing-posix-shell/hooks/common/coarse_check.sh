#!/usr/bin/env bash
# One eligible session touch permits only the read-only static backstop.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
status=0
# Debug mode keeps the Python body's stderr, which carries the reason lines.
if [[ "${WRITING_POSIX_SHELL_HOOK_DEBUG:-}" == "1" ]]; then
  python3 -I "$here/posix_shell_hooks.py" stop || status=$?
  if ((status != 0)); then
    printf 'writing-posix-shell hook: stop body exited %d\n' "$status" >&2 || exit 0
  fi
else
  python3 -I "$here/posix_shell_hooks.py" stop 2>/dev/null || status=$?
fi
# A hook never blocks the host, so the body's status is reported only in debug mode.
exit 0
