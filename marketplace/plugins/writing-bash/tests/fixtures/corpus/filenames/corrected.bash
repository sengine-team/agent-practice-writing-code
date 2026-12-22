#!/usr/bin/env bash
set -euo pipefail
files=("two words" $'line\nbreak' "literal*")
for path in "${files[@]}"; do printf "<%s>\n" "$path"; done
