#!/usr/bin/env bash
set -euo pipefail
args=("$@")
printf "<%s>\n" "${args[@]}"
