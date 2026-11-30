#!/usr/bin/env bash
set -euo pipefail
printf "old\n" > published
sed -i s/old/new/ published
cat published
