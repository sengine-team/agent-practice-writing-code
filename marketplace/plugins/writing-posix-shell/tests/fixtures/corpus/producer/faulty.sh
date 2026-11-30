#!/bin/sh
set -eu
produce() { printf '%s\n' partial; return 33; }
produce | cat > ./published
cat ./published
