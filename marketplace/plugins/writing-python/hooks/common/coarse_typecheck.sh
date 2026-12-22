#!/usr/bin/env bash
# coarse_typecheck.sh — Claude Stop advisory: run the project's print-mode
# typecheck: line as-is. Stop adds no path args or uv sync. Always exits 0.
# Opt-in: same marker as post_edit. Silence = unknown, not green.
#
# Infra-unknown (silent): no .venv when required; or typechecker executable not
# present for uv-run/bare recipes. Do not surface "Failed to spawn" as type errors.
# make typecheck / just typecheck / any other project runner or script: always attempt (project owns the recipe), but
# `just typecheck` needs `just` on PATH. The resolver only prints a just line when
# it is, so a missing `just` here means the environment changed: stay silent.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_lib.sh
source "$here/hook_lib.sh" || exit 0
gate="${WRITING_PYTHON_GATE_RESOLVER:-$hook_plugin_root/skills/writing-python/resolve_gate.sh}"
hook_stop_prepare
repo="$hook_repo"
hook_stop_resolve "$gate" typecheck
typecheck_line="$hook_line"

# --- Recognized-checker availability (no hook-driven sync/install/fetch) ---
# make *, just *: project owns the recipe — always attempt (just needs `just`).
# uv run <tool> [args]: require $repo/.venv/bin/<tool> executable.
# bare basedpyright|pyright|mypy|ty: require command -v on PATH (or venv bin).
_typecheck_tool_available() {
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

  local rest="$line"
  local via_uv=0
  if [[ "$rest" == "uv run "* ]]; then
    via_uv=1
    rest="${rest#uv run }"
  fi
  # First argv token is the typechecker.
  local tool="${rest%% *}"
  [[ -n "$tool" ]] || return 1

  case "$tool" in
    basedpyright | pyright | mypy | ty) ;;
    *)
      # A project runner or script found by gate discovery (mise, task, nox, tox, poe,
      # hatch, pdm, an explicit [gate] command, a ./scripts/ file): the project owns the
      # recipe, so attempt it, but only when its executable can start. Silence = unknown.
      command -v "$tool" >/dev/null 2>&1 && return 0
      [[ -x "$repo/$tool" ]]
      return
      ;;
  esac

  if [[ "$via_uv" -eq 1 ]]; then
    # Prefer project env binary; do not ask uv to resolve/fetch.
    [[ -x "$repo/.venv/bin/$tool" ]] && return 0
    return 1
  fi

  # Bare tool: PATH or project venv bin (if someone put it on PATH via activate).
  if command -v "$tool" >/dev/null 2>&1; then
    return 0
  fi
  [[ -x "$repo/.venv/bin/$tool" ]] && return 0
  return 1
}

# Inert when uv-run class needs a project venv and none exists.
needs_venv=0
if [[ "$typecheck_line" == *"uv run"* ]] ||
  [[ "$typecheck_line" =~ (^|[[:space:]])(basedpyright|pyright|mypy|ty)([[:space:]]|$) ]]; then
  needs_venv=1
fi
if [[ "$needs_venv" -eq 1 && ! -d "$repo/.venv" ]]; then
  # Bare tools on PATH can still run without a project .venv.
  case "$typecheck_line" in
    uv\ run\ *)
      hook_debug "skip: no .venv at $repo for ${typecheck_line}"
      exit 0
      ;;
  esac
  # bare basedpyright etc.: only need PATH
  if ! command -v "${typecheck_line%% *}" >/dev/null 2>&1; then
    hook_debug "skip: ${typecheck_line%% *} is not on PATH"
    exit 0
  fi
fi

if ! _typecheck_tool_available "$typecheck_line"; then
  hook_debug "skip: the checker for '${typecheck_line}' is not available"
  exit 0
fi

# Availability accepts a recognized bare checker from the repo venv even when
# that directory is not already on PATH. Make execution honor the same branch.
# uv-run, Makefile, justfile, and unknown recipes keep their existing environment.
typecheck_path="$PATH"
case "$typecheck_line" in
  basedpyright | basedpyright\ * | pyright | pyright\ * | mypy | mypy\ * | ty | ty\ *)
    bare_tool="${typecheck_line%% *}"
    if ! command -v "$bare_tool" >/dev/null 2>&1 && [[ -x "$repo/.venv/bin/$bare_tool" ]]; then
      typecheck_path="$repo/.venv/bin:$PATH"
    fi
    ;;
esac

hook_stop_emit typecheck "types" "lint + typecheck + scoped tests" "$typecheck_path"
