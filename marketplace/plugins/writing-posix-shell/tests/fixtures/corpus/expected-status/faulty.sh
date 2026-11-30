#!/bin/sh
set -eu
grep needle /dev/null
printf '%s\n' 'no match'
