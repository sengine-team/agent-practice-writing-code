#!/bin/sh
set -eu
set -- 'two words' 'line
break' 'literal*'
for path; do printf '<%s>\n' "$path"; done
