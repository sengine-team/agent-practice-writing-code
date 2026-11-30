#!/usr/bin/env bash
set -euo pipefail
publish() {
	local value
	if value=$(exit 32); then
		printf "%spublished\n" "$value"
		touch published
	else
		return "$?"
	fi
}
publish
