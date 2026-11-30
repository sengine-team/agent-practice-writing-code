#!/bin/sh
set -eu
set +eu
before=$-
. "${0%/*}/library-good.sh"
[ "$before" = "$-" ] || exit 96
printf '%s\n' preserved
