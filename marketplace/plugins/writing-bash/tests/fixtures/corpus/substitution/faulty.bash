#!/usr/bin/env bash
set -euo pipefail
value=$(false; printf "partial\n")
printf "%s\n" "$value"
touch published
