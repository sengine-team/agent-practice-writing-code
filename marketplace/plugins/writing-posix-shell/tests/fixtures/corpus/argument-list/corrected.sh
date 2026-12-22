#!/bin/sh
set -eu
for argument; do printf '<%s>\n' "$argument"; done
