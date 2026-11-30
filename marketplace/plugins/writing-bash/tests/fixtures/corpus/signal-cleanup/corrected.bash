#!/usr/bin/env bash
set -euo pipefail
cleanup() {
	rc=$?
	trap - EXIT
	rm -f -- scratch
	exit "$rc"
}
trap 'cleanup' EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
touch scratch
printf "ready\n"
kill -"${1-TERM}" "$$"
