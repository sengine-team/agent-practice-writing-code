#!/bin/sh
set -eu
set -- one 'two words'
printf '%s\n' "$@"
