#!/usr/bin/env bash
set -euo pipefail
produce() {
	false || return 31
	printf "partial\n"
}
if value=$(produce); then
	printf "%s\n" "$value"
	touch published
else
	exit "$?"
fi
