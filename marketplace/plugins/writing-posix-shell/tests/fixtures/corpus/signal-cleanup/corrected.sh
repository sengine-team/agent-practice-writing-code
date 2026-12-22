#!/bin/sh
set -eu
cleanup() {
	status=$?
	trap - 0 HUP INT TERM
	if rm -f ./scratch; then :; else printf '%s\n' 'cleanup failed' >&2; fi
	exit "$status"
}
trap cleanup 0
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
printf '%s\n' temporary >./scratch
printf '%s\n' ready
kill -s "${1-TERM}" "$$"
