#!/bin/sh
set -eu
printf '%s\n' temporary > ./scratch
printf '%s\n' ready
kill -s "${1-TERM}" "$$"
