#!/usr/bin/env bash
set -euo pipefail
publish() {
 local value=$(exit 32)
 printf "%spublished\n" "$value"
 touch published
}
publish
