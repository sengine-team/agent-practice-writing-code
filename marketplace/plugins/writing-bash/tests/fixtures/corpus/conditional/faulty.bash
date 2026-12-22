#!/usr/bin/env bash
set -euo pipefail
publish() {
 false
 touch published
 printf "published\n"
}
if publish; then exit 0; fi
