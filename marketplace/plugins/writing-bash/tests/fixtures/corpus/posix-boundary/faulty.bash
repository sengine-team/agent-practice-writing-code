#!/usr/bin/env bash
set -euo pipefail
dash -c 'items=(one "two words"); printf "%s\n" "${items[@]}"'
