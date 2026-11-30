#!/bin/sh
set -eu
produce() {
	(exit 31) || return "$?"
	printf '%s\n' partial
}
if value=$(produce); then
	printf '%s\n' "$value" >./published
else
	exit "$?"
fi
