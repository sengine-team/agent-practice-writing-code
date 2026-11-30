#!/bin/sh
set -eu
(exit 34) | cat | cat > ./published
printf '%s\n' published
