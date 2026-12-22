#!/bin/sh
set -eu
for path; do printf '<%s>\n' "${path#./}"; done
