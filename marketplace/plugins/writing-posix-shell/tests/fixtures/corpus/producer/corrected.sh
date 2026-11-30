#!/bin/sh
set -eu
produce() {
	printf '%s\n' partial
	return 33
}
trap 'rm -f ./stage' 0
if produce >./stage; then
	if cat ./stage >./published; then cat ./published; else exit "$?"; fi
else
	exit "$?"
fi
