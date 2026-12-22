#!/usr/bin/env bash
set -euo pipefail
value=$1
eval "printf '%s\\n' \"$value\" > published"
