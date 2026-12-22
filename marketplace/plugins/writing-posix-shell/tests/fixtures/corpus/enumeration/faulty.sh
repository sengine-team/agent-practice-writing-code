#!/bin/sh
set -eu
for path in $(printf '%s\n' 'two words' 'line
break'); do printf '<%s>\n' "$path"; done
