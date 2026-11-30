#!/usr/bin/env bash
set -euo pipefail
source "${BASH_SOURCE[0]%/*}/library.bash"
if [[ $- != *e* || $- != *u* ]]; then exit 96; fi
printf "preserved\n"
