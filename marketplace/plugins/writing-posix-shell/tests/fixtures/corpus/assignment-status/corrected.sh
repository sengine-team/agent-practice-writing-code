#!/bin/sh
set -eu
if value=$(exit 32); then
	export value
else
	exit "$?"
fi
printf '%s\n' "$value" >./published
