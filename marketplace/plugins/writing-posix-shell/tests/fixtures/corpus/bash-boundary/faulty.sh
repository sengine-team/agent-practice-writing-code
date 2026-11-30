#!/bin/sh
set -eu
values=(one 'two words')
printf '%s\n' "${values[@]}"
