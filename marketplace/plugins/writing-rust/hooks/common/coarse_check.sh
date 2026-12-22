#!/usr/bin/env bash
# coarse_check.sh — Claude Stop advisory: run the project's print-mode lint:
# line as-is. Stop adds no path args. Always exits 0.
# Opt-in: same marker as post_edit. Silence = unknown, not green.
#
# Infra-unknown (silent): cargo executable not present for cargo-class
# recipes. Do not surface "Failed to spawn" as lint findings.
# make lint / just lint: always attempt (project owns the recipe), but `just lint`
# needs `just` on PATH. The resolver only prints a just line when it is there, so a
# missing `just` here means the environment changed: stay silent.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_lib.sh
source "$here/hook_lib.sh" || exit 0
gate="${WRITING_RUST_GATE_RESOLVER:-$hook_plugin_root/skills/writing-rust/resolve_gate.sh}"
hook_stop_prepare
repo="$hook_repo"
hook_stop_resolve "$gate" lint
lint_line="$hook_line"

# --- Recognized-checker availability (no hook-driven install/fetch) ---
# make *, just *: project owns the recipe — always attempt (just needs `just`).
# cargo ...: require `cargo` on PATH.
_lint_tool_available() {
  local line="$1"
  case "$line" in
    make | make\ *)
      return 0
      ;;
    just | just\ *)
      command -v just >/dev/null 2>&1
      return
      ;;
  esac

  # First argv token is the lint runner.
  local tool="${line%% *}"
  [[ -n "$tool" ]] || return 1

  case "$tool" in
    cargo) ;;
    *)
      # A project runner or script found by gate discovery (mise, task, an explicit [gate]
      # command, a ./scripts/ file): the project owns the recipe, so attempt it, but only
      # when its executable can start. Silence = unknown.
      command -v "$tool" >/dev/null 2>&1 && return 0
      [[ -x "$repo/$tool" ]]
      return
      ;;
  esac

  command -v cargo >/dev/null 2>&1
}

if ! _lint_tool_available "$lint_line"; then
  hook_debug "skip: the tool for '${lint_line}' is not available"
  exit 0
fi

hook_stop_emit lint "lint findings" "cargo fmt --check + clippy pedantic + scoped cargo test"
