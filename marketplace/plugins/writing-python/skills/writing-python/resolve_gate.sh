#!/usr/bin/env bash
# resolve_gate.sh — print the writing-python dev gate for a project dir, or run a
# READ-ONLY verification. Used by tests, bind-project, and (Phase 2) the gate hook.
#
#   resolve_gate.sh <dir>              print the resolved dev gate (default; output is stable/contract)
#   resolve_gate.sh --run <dir>        run a uniform read-only verify in <dir>: `uvx ruff check .`
#                                      (no --fix) + `uvx basedpyright`; exit 0 if both pass, 1 if
#                                      either fails. NEVER mutates — see the RUN-mode note below.
#   resolve_gate.sh --run-file <file>  ruff-only, ISOLATED, read-only lint of ONE file (Phase 1).
#                                      exit 0 clean · 1 violation · 2 could-not-run. See RUN-FILE note.
set -euo pipefail

# Pinned, plugin-controlled ruff version for --run-file. Pinning makes the advisory deterministic
# (a new ruff release can't flood diagnostics on an unchanged repo — red-team I4) and is part of
# the K3 supply-chain fix (the version is chosen here, not by the untrusted repo). An operator may
# bump it via WRITING_PYTHON_RUFF_PIN (host/operator env — NOT settable by the untrusted repo, so
# this does not weaken K3).
RUFF_PIN="${WRITING_PYTHON_RUFF_PIN:-0.14.0}"

# --- RUN-FILE mode (Phase 1): ruff-only, isolated, read-only single-file lint.
# Why ruff-only: per-file basedpyright floods false reportMissingImports off a real venv
# (red-team K2); the typecheck backstop is NOT here — it reuses print-mode's resolved `typecheck:`
# line against the project's own .venv on a coarse trigger (never uvx, never per-file).
# Why isolated: red-team K3 feared a repo `uv.toml`/`[tool.uv]` could redirect where the `ruff`
# package is fetched from → RCE on a `.py` edit. Empirically (2026-06-29) `uvx`/`uv tool run` reads
# ONLY operator config (~/.config/uv, UV_CONFIG_FILE env) — NOT the repo's cwd uv.toml/[tool.uv] —
# so the untrusted repo cannot redirect the fetch; K3 does not reproduce for this path. We still
# pass UV_NO_CONFIG=1 + `uvx --no-config --isolated` and never cd into the repo: cheap defense-in-
# depth that also keeps the gate hermetic/deterministic against any user-global uv config. ruff
# itself STILL discovers and honors the repo's own `[tool.ruff]` LINT config (it walks up from the
# file path) — that is config-as-spec and is not an RCE vector (lint config cannot execute code or
# redirect downloads).
# Read-only: `ruff check` with NO `--fix` (never edits the file) AND `--no-cache` (ruff otherwise
# writes a `.ruff_cache/` at the repo root — for a per-write hook that would litter every repo).
# So the gate touches NOTHING in the untrusted repo.
# Exit codes are distinct so a hook can surface violations but stay silent on infra failure (I4):
#   ruff 0 → 0 (clean) · ruff 1 → 1 (violation) · ruff >=2 / uvx failure → 2 (could not run).
if [ "${1:-}" = "--run-file" ]; then
  file="${2:-}"
  if [ -z "$file" ]; then
    echo "usage: resolve_gate.sh --run-file <file>" >&2
    exit 2
  fi
  # Reject a leading-dash argument so a hostile/odd path can't be parsed as a ruff/uv flag (M1).
  case "$file" in
    -*)
      echo "resolve_gate.sh --run-file: refusing path that begins with '-': $file" >&2
      exit 2
      ;;
  esac
  if [ ! -f "$file" ]; then
    echo "resolve_gate.sh --run-file: no such file: $file" >&2
    exit 2
  fi
  # Normalize to an absolute path WITHOUT cd-ing into the repo (K3: the repo is untrusted input).
  abs="$(cd "$(dirname -- "$file")" && pwd)/$(basename -- "$file")"
  # Prove the pinned ruff is actually runnable BEFORE interpreting `check`'s exit code. uvx returns
  # exit 1 on a resolution/fetch failure (offline, bad pin) — indistinguishable by code alone from
  # ruff's own exit-1 "violations found". Without this a phantom violation would fire on a clean
  # file when uvx can't fetch ruff (red-team I4: infra-fail must not masquerade as a violation).
  if ! UV_NO_CONFIG=1 uvx --no-config --isolated "ruff@${RUFF_PIN}" --version >/dev/null 2>&1; then
    echo "resolve_gate.sh --run-file: pinned ruff@${RUFF_PIN} could not be resolved/run; not a violation" >&2
    exit 2
  fi
  echo "+ uvx ruff@${RUFF_PIN} check --no-cache (isolated, read-only) -- $abs"
  rc=0
  UV_NO_CONFIG=1 uvx --no-config --isolated "ruff@${RUFF_PIN}" check --no-cache -- "$abs" || rc=$?
  # ruff is known-runnable (pre-check passed), so its exit code is authoritative:
  if [ "$rc" -eq 0 ]; then
    exit 0   # clean
  elif [ "$rc" -eq 1 ]; then
    exit 1   # lint violations found — the advisory payload
  else
    echo "resolve_gate.sh --run-file: ruff exited $rc (e.g. broken repo ruff config); not a violation" >&2
    exit 2   # infra/config failure — distinct from a violation
  fi
fi

run_mode=0
if [ "${1:-}" = "--run" ]; then
  run_mode=1
  shift
fi
dir="${1:-.}"

# --- RUN mode: a read-only VERIFICATION backstop a controller runs on a subagent's output.
# Unlike the print-mode dev gate (which is project-shaped AND mutating — it shows `ruff --fix` +
# `ruff format`), --run is byte-identical on every project shape: it runs `ruff check` (no --fix,
# so it never autofixes/writes) + `basedpyright` directly via `uvx`, reading the project's own
# ruff/basedpyright config. It does NOT resolve the Makefile/pyproject/bare branch — the previous
# code ran `make lint`, which autofixes. This is intentionally DIFFERENT from the dev gate that
# print mode advertises.
if [ "$run_mode" -eq 1 ]; then
  # Pin ruff like --run-file (WRITING_PYTHON_RUFF_PIN / default RUFF_PIN above) so the
  # backstop does not float to a newer ruff than the advisory hook. basedpyright stays
  # unpinned: --run is a whole-tree typecheck backstop, not a supply-chain-critical
  # per-edit path; document dual oracle (project print-mode DONE vs this backstop).
  echo "+ uvx ruff@${RUFF_PIN} check ."
  ( cd "$dir" && uvx "ruff@${RUFF_PIN}" check . ) || exit 1
  echo "+ uvx basedpyright"
  ( cd "$dir" && uvx basedpyright ) || exit 1
  exit 0
fi

# --- PRINT mode (default): show the advisory dev gate. gate_discovery.py (shared with
# writing-rust and writing-typescript) walks the ladder, first match wins; this script prints
# what it found, or the generic defaults when it found nothing. The printed lines are a stable
# contract; do not change them.
#
#   1. explicit    [gate] in python-conventions.toml (root or a parent, up to the git root)
#   2. Makefile    lint:, typecheck: and test: targets, then (lower down) a gate: target
#   3. justfile    lint, typecheck and test recipes, then a gate (or check) recipe
#   4. mise        [tasks] in mise.toml, .mise.toml, mise/config.toml, plus file tasks
#   5. Taskfile    Taskfile.yml (go-task)
#   6. python      nox, tox, poethepoet, hatch scripts, pdm scripts, in that order
#   7. custom      executable scripts named like check/lint/test, CI steps, README commands:
#                  a script is used only when its role is unambiguous; CI and README lines are
#                  reported as candidates and never run
#   8. defaults    pyproject [tool.ruff*] -> uv run ruff / basedpyright / pytest, else the bare
#                  tools on PATH. Printed with `note: no project gate found; using defaults`.
#
# Why this order. An explicit declaration is the owner's word, so it wins. A Makefile stays
# ahead of a justfile so a repo that already resolved to `make` keeps resolving to it; a repo
# holding both is mid-migration or has one wrap the other. Within make and just, a complete
# lint/typecheck/test set outranks a lone gate recipe, because the Stop hook and the DONE gate
# want the separate typecheck and lint commands. Every later runner is taken whole: its
# complete set, else its gate recipe, then the next runner. A runner counts only when its
# executable is on PATH; otherwise a `note:` line says what was skipped and the walk goes on.
# Scripts, CI and README come after every real runner because they are evidence, not a gate.
#
# When scripts exist but none is clearly the gate, no commands print: `candidate:` and `ask:`
# lines tell the agent to ask the owner or to add [gate] to python-conventions.toml. The
# defaults are not guessed over a custom setup the script could see but not read.
script_path="${BASH_SOURCE[0]}"
case "$script_path" in */*) script_dir="$(cd "${script_path%/*}" && pwd)" ;; *) script_dir="$(pwd)" ;; esac
cd "$dir"
project_root="$(pwd)"
discovery=''
discovery_rc=0
helper="$script_dir/gate_discovery.py"
if [ -f "$helper" ] && command -v python3 >/dev/null 2>&1; then
  discovery="$(python3 -I "$helper" --lang python --root "$project_root" 2>&1)" || discovery_rc=$?
else
  discovery_rc=127
fi
if [ "$discovery_rc" -eq 2 ]; then
  echo "resolve_gate.sh: $discovery" >&2
  exit 2
fi
discovery_source=''
if [ "$discovery_rc" -eq 0 ]; then
  discovery_source="$(printf '%s\n' "$discovery" | sed -n 's/^source:[[:space:]]*//p' | head -n 1)"
fi
if [ -n "$discovery_source" ] && [ "$discovery_source" != none ]; then
  printf '%s\n' "$discovery"
  exit 0
fi

notes=()
if [ "$discovery_rc" -ne 0 ]; then
  notes+=("gate discovery could not run (python3 3.11+ and gate_discovery.py are needed); using defaults")
fi
if printf '%s\n' "$discovery" | grep -q '^ask:'; then
  printf '%s\n' "$discovery" | grep -E '^(source|candidate|note|ask):'
  exit 0
fi
if [ "$discovery_rc" -eq 0 ]; then
  while IFS= read -r line; do
    case "$line" in note:*) notes+=("${line#note: }") ;; esac
  done <<<"$discovery"
fi

if [ -f pyproject.toml ] && grep -qE '^\[tool\.ruff' pyproject.toml; then
  branch=pyproject
else
  branch=bare
fi

# Typecheck tool from pyproject (first match). Plugin baseline is basedpyright; do not invent
# a second policy — only switch when the project declares another checker table.
# Priority: basedpyright → pyright → mypy → ty → basedpyright default.
_resolve_typecheck() {
  # $1 = command prefix, e.g. "uv run " or ""
  local prefix="${1-}"
  if [[ -f pyproject.toml ]]; then
    if grep -qE '^\[tool\.basedpyright' pyproject.toml; then
      echo "${prefix}basedpyright"
      return
    fi
    if grep -qE '^\[tool\.pyright' pyproject.toml; then
      echo "${prefix}pyright"
      return
    fi
    if grep -qE '^\[tool\.mypy' pyproject.toml; then
      echo "${prefix}mypy"
      return
    fi
    if grep -qE '^\[tool\.ty\]' pyproject.toml; then
      echo "${prefix}ty"
      return
    fi
  fi
  echo "${prefix}basedpyright"
}

case "$branch" in
  pyproject)
    echo "source:    defaults"
    echo "lint:      uv run ruff check --fix -- <touched> && uv run ruff format -- <touched>"
    echo "typecheck: $(_resolve_typecheck 'uv run ')"
    echo "test:      uv run pytest tests/<area>   # scoped; full suite is integration-only"
    ;;
  bare)
    echo "source:    defaults"
    echo "lint:      ruff check --fix -- <touched> && ruff format -- <touched>"
    echo "typecheck: $(_resolve_typecheck '')"
    echo "test:      pytest tests/<area>"
    ;;
esac
for note in "${notes[@]+"${notes[@]}"}"; do
  echo "note:      $note"
done
echo "note:      no project gate found; using defaults"
printf '%s\n' "$discovery" | grep '^candidate:' || true
exit 0
