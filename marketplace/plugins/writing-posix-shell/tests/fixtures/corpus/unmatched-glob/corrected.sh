#!/bin/sh
set -eu
for path in ./*.txt; do
	[ -e "$path" ] || [ -L "$path" ] || continue
	printf '%s\n' "$path"
done
