#!/bin/sh
set -eu
printf '%s\n' "$(printf '%s' partial; exit 31)" > ./published
cat ./published
