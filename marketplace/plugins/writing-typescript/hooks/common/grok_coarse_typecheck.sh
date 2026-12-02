#!/usr/bin/env bash
# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/grok_coarse.sh.tmpl
# Regenerate with: just hooks
# grok_coarse_typecheck.sh — Grok Stop → shared coarse_typecheck.sh
set -euo pipefail
trap 'exit 0' ERR
if [[ "${WRITING_TYPESCRIPT_HOOK_DEBUG:-}" != "1" ]]; then
  exec 2>/dev/null
fi
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_debug.sh
if [[ -f "$here/hook_debug.sh" ]]; then source "$here/hook_debug.sh"; else hook_debug() { return 0; }; fi
plugin_root="${CLAUDE_PLUGIN_ROOT:-${GROK_PLUGIN_ROOT:-${WRITING_TYPESCRIPT_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}}}"
export CLAUDE_PLUGIN_ROOT="$plugin_root"
export WRITING_TYPESCRIPT_HOOK_HOST=grok
coarse="${WRITING_TYPESCRIPT_COARSE_BODY:-$here/coarse_typecheck.sh}"
mktemp_cmd="${WRITING_TYPESCRIPT_MKTEMP:-mktemp}"
input_file=""
cleanup() {
  [[ -z "$input_file" ]] || rm -f "$input_file" >/dev/null 2>&1 || true
}
trap cleanup EXIT
input_file="$("$mktemp_cmd")"
cat >"$input_file"
out="$(bash "$coarse" <"$input_file")" || {
  hook_debug "skip: end-of-turn body exited nonzero; failing open"
  exit 0
}
if [[ -z "$out" ]]; then
  hook_debug "skip: end-of-turn body produced no advisory"
  exit 0
fi
printf '%s\n' "$out"
