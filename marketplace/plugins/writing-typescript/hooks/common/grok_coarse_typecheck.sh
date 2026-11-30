#!/usr/bin/env bash
# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/grok_coarse.sh.tmpl
# Regenerate with: make hooks
# grok_coarse_typecheck.sh — Grok Stop → shared coarse_typecheck.sh
set -euo pipefail
trap 'exit 0' ERR
exec 2>/dev/null
here="$(cd "$(dirname "$0")" && pwd)"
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
out="$(bash "$coarse" <"$input_file" 2>/dev/null)" || exit 0
[[ -n "$out" ]] || exit 0
printf '%s\n' "$out"
