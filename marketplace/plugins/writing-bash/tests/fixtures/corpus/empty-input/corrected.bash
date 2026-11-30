#!/usr/bin/env bash
set -euo pipefail
if [[ -z ${1-} ]]; then
	printf "input required\n" >&2
	exit 64
fi
printf "%s" "$1" >published
