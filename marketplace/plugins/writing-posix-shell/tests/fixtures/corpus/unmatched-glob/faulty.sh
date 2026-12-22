#!/bin/sh
set -eu
for path in ./*.txt; do printf '%s\n' "$path"; done
