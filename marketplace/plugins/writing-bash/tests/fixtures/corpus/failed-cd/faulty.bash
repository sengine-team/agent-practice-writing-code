#!/usr/bin/env bash
set -euo pipefail
publish() { cd missing; touch published; }
if publish; then exit 0; fi
