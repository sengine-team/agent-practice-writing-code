#!/usr/bin/env bash
# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/grok_coarse.sh.tmpl
# Regenerate with: make hooks
# grok_coarse_check.sh — Grok Stop → shared coarse_check.sh
set -euo pipefail
trap 'exit 0' ERR
exec 2>/dev/null
here="$(cd "$(dirname "$0")" && pwd)"
plugin_root="${CLAUDE_PLUGIN_ROOT:-${GROK_PLUGIN_ROOT:-${WRITING_POSIX_SHELL_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}}}"
export CLAUDE_PLUGIN_ROOT="$plugin_root"
export WRITING_POSIX_SHELL_HOOK_HOST=grok
coarse="${WRITING_POSIX_SHELL_COARSE_BODY:-$here/coarse_check.sh}"
mktemp_cmd="${WRITING_POSIX_SHELL_MKTEMP:-mktemp}"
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
