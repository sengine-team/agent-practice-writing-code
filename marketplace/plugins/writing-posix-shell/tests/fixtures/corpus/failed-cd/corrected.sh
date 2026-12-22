#!/bin/sh
set -eu
publish() {
	cd ./missing || return 37
	printf '%s\n' wrong-place >./published
}
if publish; then exit 0; else exit "$?"; fi
