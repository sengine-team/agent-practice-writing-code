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
# shellcheck source=hook_debug.sh
if [[ -f "$here/hook_debug.sh" ]]; then source "$here/hook_debug.sh"; else hook_debug() { return 0; }; fi
plugin_root="${CLAUDE_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}"
gate="${WRITING_PYTHON_GATE_RESOLVER:-$plugin_root/skills/writing-python/resolve_gate.sh}"
ledger="${WRITING_PYTHON_TOUCH_LEDGER:-$here/python_touch_ledger.py}"
input="$(cat)"
git_cmd="${WRITING_PYTHON_GIT:-git}"
hook_cwd="$(pwd -P 2>/dev/null || pwd)"

# Stop runs with project cwd; prefer git root.
repo=""
repo_candidate=""
if repo_candidate="$("$git_cmd" rev-parse --show-toplevel 2>/dev/null)"; then
  repo="$repo_candidate"
fi
[[ -z "$repo" ]] && repo="$hook_cwd"
if [[ ! -d "$repo" ]]; then
  hook_debug "skip: project directory $repo does not exist"
  exit 0
fi

# Consume the one-shot marker before any opt-in, resolver, availability, or
# project command work. Unknown ledger state must never run the expensive gate.
if [[ ! -f "$ledger" ]]; then
  hook_debug "skip: touch ledger $ledger is missing"
  exit 0
fi
if ! printf '%s' "$input" | python3 "$ledger" consume "$repo" >/dev/null 2>&1; then
  hook_debug "skip: no edit record to consume for this session"
  exit 0
fi

state="$(bash "$here/opt_in.sh" "$repo" 2>/dev/null)" || {
  hook_debug "skip: opt-in marker .claude/writing-python-gate.local is tracked by git; refusing it"
  exit 0
}
if [[ "$state" != "enabled" ]]; then
  hook_debug "skip: not opted in (marker .claude/writing-python-gate.local missing)"
  exit 0
fi

print_out="$(bash "$gate" "$repo" 2>/dev/null)" || {
  hook_debug "skip: gate resolver could not print the gate for $repo"
  exit 0
}
# First typecheck: line; strip label + leading spaces.
typecheck_line="$(
  printf '%s\n' "$print_out" | sed -n 's/^typecheck:[[:space:]]*//p' | head -n 1
)"
typecheck_line="${typecheck_line%%#*}" # drop trailing comments from print mode
typecheck_line="$(printf '%s' "$typecheck_line" | sed 's/[[:space:]]*$//')"
if [[ -z "$typecheck_line" ]]; then
  hook_debug "skip: resolver printed no typecheck: line"
  exit 0
fi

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

rc=0
# Run as-is at repo root. Stop inserts no uv sync; project-owned recipes may.
# Capture all output for advisory.
out="$(
  cd "$repo" && PATH="$typecheck_path" bash -c "$typecheck_line" 2>&1
)" || rc=$?

if [[ "$rc" -eq 0 ]]; then
  hook_debug "skip: ${typecheck_line} passed (exit 0)"
  exit 0
fi
hook_debug "ran: ${typecheck_line} exited $rc; emitting advisory"

# Truncate huge typecheck floods for the hook payload.
max=8000
if ((${#out} > max)); then
  out="${out:0:max}
… (truncated; re-run project typecheck for full output)"
fi

python3 - "$typecheck_line" "$rc" "$out" <<'PY'
import json
import sys

cmd, rc_s, out = sys.argv[1], sys.argv[2], sys.argv[3]
ctx = (
    "writing-python coarse typecheck (advisory Stop):\n"
    f"command: {cmd}\n"
    f"exit: {rc_s}\n"
    f"{out.rstrip()}\n"
    "Hooks never satisfy DONE. Fix types or re-run the project gate "
    "(lint + typecheck + scoped tests). Silence or no-op is unknown, not green."
)
print(
    json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "Stop",
                "additionalContext": ctx,
            }
        }
    )
)
PY
exit 0
