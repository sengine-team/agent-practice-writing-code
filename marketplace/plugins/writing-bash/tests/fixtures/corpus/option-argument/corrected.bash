#!/usr/bin/env bash
set -euo pipefail
cp -- "$1" published
cat published
