#!/bin/sh
set -eu
eval "printf '%s\\n' \"$1\" > ./published"
