#!/usr/bin/env bash
set -euo pipefail
shopt -s nullglob
for path in *.txt; do printf "%s\n" "$path"; done
