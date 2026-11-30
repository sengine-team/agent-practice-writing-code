#!/usr/bin/env bash
set -euo pipefail
value=$1
command=(printf '%s\n' "$value")
"${command[@]}" >published
cat published
