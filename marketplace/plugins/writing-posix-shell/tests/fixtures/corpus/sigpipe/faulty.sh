#!/bin/sh
set -eu
# The reader succeeds while yes dies on SIGPIPE. The pipeline hides that status.
yes first | head -n 1 > ./published
cat ./published
