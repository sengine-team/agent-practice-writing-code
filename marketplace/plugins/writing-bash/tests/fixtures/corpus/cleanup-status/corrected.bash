#!/usr/bin/env bash
set -euo pipefail
cleanup() {
	rc=$?
	trap - EXIT
	rm -f -- scratch
	exit "$rc"
}
trap 'cleanup' EXIT
touch scratch
(exit 29)
