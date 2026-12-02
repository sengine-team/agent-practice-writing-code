#!/usr/bin/env bash
# Advisory only; the Python body classifies paths before static inspection.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
status=0
# Debug mode keeps the Python body's stderr, which carries the reason lines.
if [[ "${WRITING_POSIX_SHELL_HOOK_DEBUG:-}" == "1" ]]; then
  python3 -I "$here/posix_shell_hooks.py" post || status=$?
  if ((status != 0)); then
    printf 'writing-posix-shell hook: post body exited %d\n' "$status" >&2 || exit 0
  fi
else
  python3 -I "$here/posix_shell_hooks.py" post 2>/dev/null || status=$?
fi
# A hook never blocks the host, so the body's status is reported only in debug mode.
exit 0
