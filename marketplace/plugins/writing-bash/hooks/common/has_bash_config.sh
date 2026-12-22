#!/usr/bin/env bash
# Static ownership uses shell evidence and optional config; config is not required.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
python3 -I - "$here" "${1:?root}" "${2:?file}" <<'PY'
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from file_predicate import accepts_file

try:
    accepted = accepts_file(Path(sys.argv[2]), Path(sys.argv[3]))
except (OSError, ValueError):
    accepted = False
raise SystemExit(0 if accepted else 1)
PY
