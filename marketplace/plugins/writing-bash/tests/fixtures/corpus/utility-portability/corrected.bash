#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp ./staged.XXXXXX)
trap 'rm -f -- "$tmp"' EXIT
printf "old\n" | sed s/old/new/ >"$tmp"
chmod 0644 "$tmp"
mv -- "$tmp" published
cat published
