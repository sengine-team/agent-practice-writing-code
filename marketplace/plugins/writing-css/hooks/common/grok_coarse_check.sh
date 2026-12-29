#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
bash "$here/coarse_check.sh" ||
  printf 'writing-css hook: grok_coarse_check.sh: coarse_check.sh exited %d\n' "$?" >&2
exit 0
