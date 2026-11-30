#!/usr/bin/env bash
set -euo pipefail
produce() { printf "partial\n"; return 33; }
while IFS= read -r line; do printf "%s\n" "$line"; done < <(produce)
touch published
