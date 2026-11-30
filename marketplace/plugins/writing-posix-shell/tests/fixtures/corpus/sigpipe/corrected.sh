#!/bin/sh
set -eu
# Materialize a bounded producer; no early-closing pipeline reader.
trap 'rm -f ./stage' 0
if awk 'BEGIN { for (i=0; i<10000; i++) print "first" }' >./stage; then :; else exit "$?"; fi
if IFS= read -r first <./stage; then printf '%s\n' "$first"; else exit "$?"; fi
