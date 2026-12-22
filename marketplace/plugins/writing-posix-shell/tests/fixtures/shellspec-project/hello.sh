#!/bin/sh
set -eu
if [ "$#" -ne 1 ]; then exit 64; fi
printf 'hello <%s>\n' "$1"
