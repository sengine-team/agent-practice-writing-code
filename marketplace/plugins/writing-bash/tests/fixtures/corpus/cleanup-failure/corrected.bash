#!/usr/bin/env bash
set -euo pipefail
cleanup() {
	rc=$?
	trap - EXIT
	if ! rm -f -- scratch; then
		printf 'cleanup failed\n' >&2
		if [[ $rc -eq 0 ]]; then rc=1; fi
	fi
	exit "$rc"
}
trap 'cleanup' EXIT
touch scratch
(exit 29)
