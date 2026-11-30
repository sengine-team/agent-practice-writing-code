#!/bin/sh
set -eu
cleanup() {
	status=$?
	trap - 0
	if rm -f ./scratch; then :; else printf '%s\n' 'cleanup failed' >&2; fi
	exit "$status"
}
trap cleanup 0
printf '%s\n' temporary >./scratch
(exit 29)
