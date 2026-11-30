#!/usr/bin/env bash
set -euo pipefail
file="${1:?file}"
case "$file" in *.ts|*.tsx|*.mts|*.cts) ;; *) exit 1 ;; esac
dir="$(cd "$(dirname -- "$file")" && pwd)"
while :; do
  if [[ -f "$dir/package.json" ]]; then
    [[ -f "$dir/tsconfig.json" ]] || exit 1
    for config in eslint.config.js eslint.config.mjs eslint.config.cjs eslint.config.ts eslint.config.mts eslint.config.cts; do
      [[ ! -f "$dir/$config" ]] || exit 0
    done
    exit 1
  fi
  parent="$(dirname -- "$dir")"
  [[ "$parent" == "$dir" ]] && exit 1
  dir="$parent"
done
