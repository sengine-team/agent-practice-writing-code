#!/bin/sh
set -eu
arguments=$*
for argument in $arguments; do printf '<%s>\n' "$argument"; done
