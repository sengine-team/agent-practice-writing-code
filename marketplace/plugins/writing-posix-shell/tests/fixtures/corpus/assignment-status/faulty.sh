#!/bin/sh
set -eu
# export is POSIX; like nonportable local, its status masks the substitution.
export value="$(exit 32)"
printf '%s\n' published > ./published
printf '%s\n' published
