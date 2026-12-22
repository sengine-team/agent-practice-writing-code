#!/usr/bin/env bash
set -euo pipefail
publish() {
	false || return 47
	touch published
	printf "published\n"
}
if publish; then exit 0; else exit "$?"; fi
