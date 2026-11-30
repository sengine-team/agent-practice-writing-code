#!/usr/bin/env bash
set -euo pipefail
dash -c 'set -- one "two words"; printf "%s\n" "$@"'
