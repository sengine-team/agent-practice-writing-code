#!/bin/sh
set -eu
publish() {
	(exit 47) || return "$?"
	printf '%s\n' published >./published
}
if publish; then exit 0; else exit "$?"; fi
