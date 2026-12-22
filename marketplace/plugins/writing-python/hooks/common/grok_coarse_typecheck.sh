#!/usr/bin/env bash
# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/grok_coarse.sh.tmpl
# Regenerate with: just hooks
# grok_coarse_typecheck.sh — Grok Stop → shared coarse_typecheck.sh
set -euo pipefail
trap 'exit 0' ERR
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_lib.sh
source "$here/hook_lib.sh" 2>/dev/null
hook_adapter_init grok COARSE_BODY coarse_typecheck.sh
input_file=""
trap hook_tmp_cleanup EXIT
hook_tmp_new input_file
cat >"$input_file"
out="$(bash "$hook_body" <"$input_file")" || {
  hook_debug "skip: end-of-turn body exited nonzero; failing open"
  exit 0
}
if [[ -z "$out" ]]; then
  hook_debug "skip: end-of-turn body produced no advisory"
  exit 0
fi
printf '%s\n' "$out"
