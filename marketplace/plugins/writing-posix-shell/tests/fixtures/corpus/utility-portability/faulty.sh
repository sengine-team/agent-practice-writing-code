#!/bin/sh
set -eu
printf '%s\n' old > ./published
# TEST_SED selects a controlled option model, not an actual BSD deployment.
sed_tool=${TEST_SED-sed}
"$sed_tool" -i 's/old/new/' ./published
cat ./published
