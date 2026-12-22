#!/usr/bin/env bash
set -euo pipefail
publish() {
	cd missing || return 37
	touch published
}
if publish; then exit 0; else exit "$?"; fi
