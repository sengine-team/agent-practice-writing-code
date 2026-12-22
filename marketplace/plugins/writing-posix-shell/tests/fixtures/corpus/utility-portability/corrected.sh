#!/bin/sh
set -eu
printf '%s\n' old >./published
trap 'rm -f ./stage' 0
# TEST_SED selects a controlled option model, not an actual BSD deployment.
sed_tool=${TEST_SED-sed}
"$sed_tool" 's/old/new/' ./published >./stage
chmod 644 ./stage
mv ./stage ./published
cat ./published
