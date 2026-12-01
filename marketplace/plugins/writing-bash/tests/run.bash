#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
exec uvx --with pytest-timeout pytest "$here" -q
