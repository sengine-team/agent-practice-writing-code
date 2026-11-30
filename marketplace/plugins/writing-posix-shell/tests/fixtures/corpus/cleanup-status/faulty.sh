#!/bin/sh
set -eu
cleanup() { rm -f ./scratch; exit "$?"; }
trap cleanup 0
printf '%s\n' temporary > ./scratch
exit 29
