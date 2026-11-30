#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp ./staged.XXXXXX)
trap 'rm -f -- "$tmp"' EXIT
printf "payload\n" >"$tmp"
chmod 0644 "$tmp"
mv -- "$tmp" published
