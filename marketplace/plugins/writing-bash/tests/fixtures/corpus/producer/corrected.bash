#!/usr/bin/env bash
set -euo pipefail
produce() {
	printf "partial\n"
	return 33
}
tmp=$(mktemp ./producer.XXXXXX)
trap 'rm -f -- "$tmp"' EXIT
if produce >"$tmp"; then
	cat -- "$tmp"
	touch published
else
	exit "$?"
fi
