#!/bin/sh
set -eu
set +eu
before=$-
. "${0%/*}/library-bad.sh"
[ "$before" = "$-" ] || exit 96
printf '%s\n' preserved
