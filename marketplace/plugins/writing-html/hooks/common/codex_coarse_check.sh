#!/usr/bin/env bash
# Codex Stop adapter. Always exits 0.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
bash "$here/coarse_check.sh"
exit 0
