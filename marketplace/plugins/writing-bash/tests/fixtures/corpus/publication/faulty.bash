#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp ./staged.XXXXXX)
printf "payload\n" > "$tmp"
mv -- "$tmp" published
