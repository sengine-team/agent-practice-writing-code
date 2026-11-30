#!/usr/bin/env bash
set -euo pipefail
for path in *.txt; do printf "%s\n" "$path"; done
