#!/usr/bin/env bash
# resolve_gate.sh — print the writing-python dev gate, or run a read-only backstop.
set -euo pipefail

RUFF_PIN="${WRITING_PYTHON_RUFF_PIN:-0.14.0}"
script_path="${BASH_SOURCE[0]}"
case "$script_path" in */*) script_dir="$(cd "${script_path%/*}" && pwd)" ;; *) script_dir="$(pwd)" ;; esac

if [ "${1:-}" = "--run-file" ]; then
  file="${2:-}"
  [ -n "$file" ] || { echo "usage: resolve_gate.sh --run-file <file>" >&2; exit 2; }
  case "$file" in -*) echo "resolve_gate.sh --run-file: refusing path that begins with '-': $file" >&2; exit 2 ;; esac
  [ -f "$file" ] || { echo "resolve_gate.sh --run-file: no such file: $file" >&2; exit 2; }
  abs="$(cd "$(dirname -- "$file")" && pwd)/$(basename -- "$file")"
  UV_NO_CONFIG=1 uvx --no-config --isolated "ruff@${RUFF_PIN}" --version >/dev/null 2>&1 || {
    echo "resolve_gate.sh --run-file: pinned ruff@${RUFF_PIN} could not be resolved/run; not a violation" >&2
    exit 2
  }
  echo "+ uvx ruff@${RUFF_PIN} check --no-cache (isolated, read-only) -- $abs"
  rc=0
  UV_NO_CONFIG=1 uvx --no-config --isolated "ruff@${RUFF_PIN}" check --no-cache -- "$abs" || rc=$?
  [ "$rc" -eq 0 ] && exit 0
  [ "$rc" -eq 1 ] && exit 1
  echo "resolve_gate.sh --run-file: ruff exited $rc (e.g. broken repo ruff config); not a violation" >&2
  exit 2
fi

run_mode=0
if [ "${1:-}" = "--run" ]; then run_mode=1; shift; fi
dir="${1:-.}"

if [ "$run_mode" -eq 1 ]; then
  echo "+ uvx ruff@${RUFF_PIN} check ."
  ( cd "$dir" && uvx "ruff@${RUFF_PIN}" check . ) || exit 1
  echo "+ uvx basedpyright"
  ( cd "$dir" && uvx basedpyright ) || exit 1
  if [ -f "$script_dir/check_python_ast.py" ] && command -v python3 >/dev/null 2>&1; then
    echo "+ python3 check_python_ast.py ."
    ( cd "$dir" && python3 -I "$script_dir/check_python_ast.py" . ) || exit 1
  fi
  exit 0
fi

cd "$dir"
project_root="$(pwd)"
# shellcheck source=gate_discover.sh
source "$script_dir/gate_discover.sh"
gate_discover "$script_dir" --lang python --root "$project_root"
if gate_found; then
  printf '%s\n' "$discovery"
  exit 0
fi

notes=()
[ "$discovery_rc" -eq 0 ] || notes+=("gate discovery could not run (python3 3.11+ and gate_discovery.py are needed); using defaults")
if printf '%s\n' "$discovery" | grep -q '^ask:'; then
  printf '%s\n' "$discovery" | grep -E '^(source|candidate|note|ask):'
  exit 0
fi
if [ "$discovery_rc" -eq 0 ]; then
  while IFS= read -r line; do
    case "$line" in note:*) notes+=("${line#note: }") ;; esac
  done <<<"$discovery"
fi

branch=bare
if [ -f pyproject.toml ] && grep -qE '^\[tool\.ruff' pyproject.toml; then branch=pyproject; fi

_resolve_typecheck() {
  local prefix="${1-}" tool pat
  if [[ -f pyproject.toml ]]; then
    for tool in basedpyright pyright mypy ty; do
      pat="^\[tool\.${tool}"
      [[ "$tool" = ty ]] && pat='^\[tool\.ty\]'
      if grep -qE "$pat" pyproject.toml; then echo "${prefix}${tool}"; return; fi
    done
  fi
  echo "${prefix}basedpyright"
}

if [ "$branch" = pyproject ]; then
  echo "source:    defaults"
  echo "lint:      uv run ruff check --fix -- <touched> && uv run ruff format -- <touched>"
  echo "typecheck: $(_resolve_typecheck 'uv run ')"
  echo "test:      uv run pytest tests/<area>   # scoped; full suite is integration-only"
else
  echo "source:    defaults"
  echo "lint:      ruff check --fix -- <touched> && ruff format -- <touched>"
  echo "typecheck: $(_resolve_typecheck '')"
  echo "test:      pytest tests/<area>"
fi
for note in "${notes[@]+"${notes[@]}"}"; do echo "note:      $note"; done
echo "note:      no project gate found; using defaults"
gate_lines candidate
exit 0
