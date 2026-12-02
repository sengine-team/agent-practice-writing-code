#!/usr/bin/env bash
# Advisory only; the Python body classifies paths before static inspection.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
# Debug mode keeps the Python body's stderr, which carries the reason lines.
if [[ "${WRITING_BASH_HOOK_DEBUG:-}" == "1" ]]; then
  python3 -I "$here/bash_hooks.py" post || true
else
  python3 -I "$here/bash_hooks.py" post 2>/dev/null || true
fi
