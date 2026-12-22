#!/usr/bin/env bash
set -euo pipefail
if printf "hay\n" | grep needle; then
	:
else
	rc=$?
	if [[ $rc -eq 1 ]]; then printf "no match\n"; else exit "$rc"; fi
fi
