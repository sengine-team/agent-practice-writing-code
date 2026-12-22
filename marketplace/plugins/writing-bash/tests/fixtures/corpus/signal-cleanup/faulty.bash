#!/usr/bin/env bash
set -euo pipefail
touch scratch
printf "ready\n"
kill -"${1-TERM}" "$$"
