#!/bin/sh
set -eu
if [ "$#" -ne 1 ] || [ -z "${1-}" ]; then
	printf '%s\n' 'input required' >&2
	exit 64
fi
printf '%s\n' "$1" >./published
