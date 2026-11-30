#!/usr/bin/env bash
set -euo pipefail
file="${1:?file}"
dir="$(cd "$(dirname -- "$file")" && pwd)"
while :; do
  if [[ -f "$dir/ruff.toml" || -f "$dir/.ruff.toml" ]]; then
    exit 0
  fi
  if [[ -f "$dir/pyproject.toml" ]] && grep -qE '^\[tool\.ruff' "$dir/pyproject.toml"; then
    exit 0
  fi
  parent="$(dirname -- "$dir")"
  [[ "$parent" == "$dir" ]] && exit 1
  dir="$parent"
done
