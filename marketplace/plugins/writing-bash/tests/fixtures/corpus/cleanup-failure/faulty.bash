#!/usr/bin/env bash
set -euo pipefail
touch scratch
trap 'rm -f -- scratch; exit 0' EXIT
(exit 29)
