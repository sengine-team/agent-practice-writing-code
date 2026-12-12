#!/usr/bin/env bash
# coarse_typecheck.sh — Claude Stop advisory for writing-js.
# Runs the resolved typecheck line after a recorded edit. Always exits 0.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_lib.sh
source "$here/hook_lib.sh" || exit 0
gate="${WRITING_JS_GATE_RESOLVER:-$hook_plugin_root/skills/writing-js/resolve_gate.sh}"
hook_stop_prepare
hook_stop_resolve "$gate" typecheck
hook_stop_emit typecheck "the JavaScript findings" "oxlint + node --check + optional tsc --checkJs + scoped tests"
