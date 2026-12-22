#!/usr/bin/env bash
# has_cargo_config.sh <file>
# Walk up from <file> looking for a Cargo.toml. On a match, print the
# directory that carries it (the crate root) and exit 0. If none is found
# by the filesystem root, print nothing and exit 1.
set -euo pipefail
file="${1:?file}"
dir="$(cd "$(dirname -- "$file")" && pwd)"
while :; do
  if [[ -f "$dir/Cargo.toml" ]]; then
    echo "$dir"
    exit 0
  fi
  parent="$(dirname -- "$dir")"
  [[ "$parent" == "$dir" ]] && exit 1
  dir="$parent"
done
