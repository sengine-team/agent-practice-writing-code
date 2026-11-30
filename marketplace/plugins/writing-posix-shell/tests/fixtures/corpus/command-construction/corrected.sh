#!/bin/sh
set -eu
printf '%s\n' "$1" >./published
cat ./published
