#!/bin/sh
set -eu
publish() {
	(exit 47)
	printf '%s\n' published > ./published
	printf '%s\n' published
}
if publish; then exit 0; else exit "$?"; fi
