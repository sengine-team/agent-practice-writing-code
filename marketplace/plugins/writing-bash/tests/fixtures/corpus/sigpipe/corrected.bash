#!/usr/bin/env bash
set -euo pipefail
seq 1 100000 | awk 'NR == 1 { print }'
touch published
