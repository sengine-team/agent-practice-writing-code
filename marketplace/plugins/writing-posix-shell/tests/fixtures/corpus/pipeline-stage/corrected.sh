#!/bin/sh
set -eu
# The fixture's cwd is a private test directory. Use a private directory in production.
trap 'rm -f ./first ./second' 0
if (exit 34) >./first; then :; else exit "$?"; fi
if cat ./first >./second; then :; else exit "$?"; fi
if cat ./second >./published; then :; else exit "$?"; fi
printf '%s\n' published
