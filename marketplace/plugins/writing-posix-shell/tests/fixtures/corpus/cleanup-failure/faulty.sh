#!/bin/sh
set -eu
# TEST_RM injects a deterministic failing executable in this test.
rm_tool=${TEST_RM-rm}
cleanup() { "$rm_tool" -f ./scratch; exit "$?"; }
trap cleanup 0
printf '%s\n' temporary > ./scratch
exit 29
