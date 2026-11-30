#!/bin/sh
set -eu
names='two words
line
break
literal*'
for path in $names; do printf '<%s>\n' "$path"; done
