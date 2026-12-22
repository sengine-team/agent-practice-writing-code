#!/usr/bin/env bash
set -euo pipefail
source "${BASH_SOURCE[0]%/*}/library-good.bash"
[[ $- == *e* && $- == *u* ]]
[[ -o pipefail ]]
printf "preserved\n"
