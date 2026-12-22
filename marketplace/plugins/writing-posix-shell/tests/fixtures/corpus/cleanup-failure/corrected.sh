#!/bin/sh
set -eu
# TEST_RM injects a deterministic failing executable in this test.
rm_tool=${TEST_RM-rm}
cleanup() {
	status=$?
	trap - 0
	if "$rm_tool" -f ./scratch; then :; else printf '%s\n' 'cleanup failed' >&2; fi
	exit "$status"
}
trap cleanup 0
printf '%s\n' temporary >./scratch
(exit 29)
