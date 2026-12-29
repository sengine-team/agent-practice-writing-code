#!/usr/bin/env bash
set -euo pipefail

fail() { printf 'error: %s\n' "$1" >&2; exit 2; }
# Run mode state. The run-mode functions set these in the main shell, so fail ends the script.
gate_temporary='' gate_anchor='' gate_root='' gate_config=''
gate_files=() gate_sources=()

nearest_file() {
  local cursor=$1 name=$2 boundary=${3:-/}
  while :; do
    if [[ -f "$cursor/$name" ]]; then printf '%s\n' "$cursor/$name"; return 0; fi
    [[ "$cursor" == "$boundary" || "$cursor" == / ]] && return 1
    cursor=$(dirname -- "$cursor")
  done
}

is_typescript_source() {
  case $1 in *.ts|*.tsx|*.mts|*.cts) return 0 ;; *) return 1 ;; esac
}

parse_run_arguments() {
  local trusted=false
  [[ $# -gt 0 ]] || fail 'usage: resolve_gate.sh --run <path> --trusted-repo --file <path> [...]'
  gate_anchor=$1
  shift
  while (($#)); do
    case $1 in
      --trusted-repo)
        ! $trusted || fail 'duplicate --trusted-repo'
        trusted=true; shift ;;
      --file)
        [[ $# -ge 2 && -n "$2" ]] || fail '--file requires a path'
        gate_files+=("$2"); shift 2 ;;
      *) fail 'unsupported run-mode argument' ;;
    esac
  done
  $trusted || fail 'ESLint config executes trusted repository code; pass --trusted-repo only for a trusted repository'
  ((${#gate_files[@]})) || fail 'run mode requires at least one --file'
}

find_run_root() {
  local canonical
  [[ -e "$gate_anchor" ]] || fail 'run path does not exist'
  canonical=$(realpath -e -- "$gate_anchor") || fail 'cannot resolve run path'
  [[ -d "$canonical" ]] || canonical=$(dirname -- "$canonical")
  gate_root=$(nearest_file "$canonical" package.json 2>/dev/null) || fail 'no package root found for run path'
  gate_root=$(dirname -- "$gate_root")
}

# Check one --file path, add it to gate_sources and select its tsconfig.json.
add_source_file() {
  local canonical file_root config
  [[ -e "$1" ]] || fail 'source file does not exist'
  canonical=$(realpath -e -- "$1") || fail 'cannot resolve source file'
  [[ -f "$canonical" ]] || fail 'source path must be a file'
  is_typescript_source "$canonical" || fail 'unsupported source extension'
  case $canonical in "$gate_root"/*) ;; *) fail 'source file escapes package root' ;; esac
  file_root=$(nearest_file "$(dirname -- "$canonical")" package.json "$gate_root" 2>/dev/null) || fail 'source file has no package root'
  [[ "$(dirname -- "$file_root")" == "$gate_root" ]] || fail 'source files have mixed package roots'
  config=$(nearest_file "$(dirname -- "$canonical")" tsconfig.json "$gate_root" 2>/dev/null) || fail 'no tsconfig.json selected for source file'
  [[ -n "$gate_config" ]] || gate_config=$config
  [[ "$config" == "$gate_config" ]] || fail 'source files select different nearest tsconfig.json files'
  gate_sources+=("$canonical")
}

run_eslint() {
  local status output
  set +e
  (cd -- "$gate_root" && "$1" --no-error-on-unmatched-pattern "${gate_sources[@]}") >"$gate_temporary/eslint.out" 2>&1
  status=$?
  set -e
  ((status != 0)) || return 0
  ((status < 128)) || fail 'eslint terminated by signal'
  output=$(<"$gate_temporary/eslint.out")
  ((status == 1)) || fail 'eslint infrastructure failure'
  printf '%s\n' "$output" >&2
  exit 1
}

# Succeed when tsc reported at least one error and every error names a TypeScript file that exists.
has_only_source_diagnostics() {
  local line reported diagnostic_path found=false
  while IFS= read -r line; do
    if [[ "$line" =~ ^(.+)\([0-9]+,[0-9]+\):\ error\ TS[0-9]+: ]]; then
      reported=${BASH_REMATCH[1]}
      [[ "$reported" == /* ]] || reported=$gate_root/$reported
      diagnostic_path=$(realpath -e -- "$reported" 2>/dev/null) || return 1
      [[ -f "$diagnostic_path" ]] || return 1
      is_typescript_source "$diagnostic_path" || return 1
      found=true
    elif [[ "$line" =~ ^error\ TS[0-9]+: ]]; then
      return 1
    fi
  done <"$1"
  $found
}

run_tsc() {
  local status output
  set +e
  (cd -- "$gate_root" && "$1" --noEmit --pretty false -p "$gate_config" --incremental true --tsBuildInfoFile "$gate_temporary/gate.tsbuildinfo") >"$gate_temporary/tsc.out" 2>&1
  status=$?
  set -e
  ((status != 0)) || return 0
  ((status < 128)) || fail 'tsc terminated by signal'
  output=$(<"$gate_temporary/tsc.out")
  has_only_source_diagnostics "$gate_temporary/tsc.out" || fail 'tsc failed without recognized source diagnostics'
  printf '%s\n' "$output" >&2
  exit 1
}

run_gate() {
  local argument eslint tsc
  parse_run_arguments "$@"
  find_run_root
  for argument in "${gate_files[@]}"; do
    add_source_file "$argument"
  done
  eslint="$gate_root/node_modules/.bin/eslint" tsc="$gate_root/node_modules/.bin/tsc"
  [[ -x "$eslint" && -f "$eslint" ]] || fail 'package-local eslint binary is missing'
  [[ -x "$tsc" && -f "$tsc" ]] || fail 'package-local tsc binary is missing'
  gate_temporary=$(mktemp -d) || fail 'cannot create temporary output directory'
  trap 'rm -rf -- "$gate_temporary"' EXIT HUP INT TERM
  run_eslint "$eslint"
  run_tsc "$tsc"
}

if [[ ${1:-} == --run ]]; then
  shift
  run_gate "$@"
  exit 0
fi

[[ $# -eq 1 && -n "$1" ]] || fail 'usage: resolve_gate.sh <path>'
target=$1
[[ -e "$target" ]] || fail 'path does not exist'
if [[ -d "$target" ]]; then start=$(cd -- "$target" && pwd -P); else start=$(cd -- "$(dirname -- "$target")" && pwd -P); fi

package_root='' toml_root='' cursor=$start
while :; do
  [[ -n "$package_root" || ! -f "$cursor/package.json" ]] || package_root=$cursor
  [[ -n "$toml_root" || ! -f "$cursor/typescript-conventions.toml" ]] || toml_root=$cursor
  [[ "$cursor" == / ]] && break
  cursor=$(dirname -- "$cursor")
done

if [[ -n "$package_root" ]]; then
  root=$package_root package_json=$package_root/package.json conventions='' cursor=$start
  while :; do
    if [[ -f "$cursor/typescript-conventions.toml" ]]; then conventions=$cursor/typescript-conventions.toml; break; fi
    [[ "$cursor" == "$root" ]] && break
    cursor=$(dirname -- "$cursor")
  done
elif [[ -n "$toml_root" ]]; then
  root=$toml_root package_json='' conventions=$toml_root/typescript-conventions.toml
else
  fail 'no runnable TypeScript root found'
fi

json_field() {
  python3 -c 'import json,sys; data=json.load(open(sys.argv[1], encoding="utf-8")); value=data.get(sys.argv[2], ""); print(value if isinstance(value, str) else "")' "$1" "$2"
}
json_script() {
  python3 -c 'import json,sys; data=json.load(open(sys.argv[1], encoding="utf-8")); scripts=data.get("scripts", {}); isinstance(scripts, dict) or sys.exit(1); key=next((key for key in sys.argv[2:] if key in scripts), ""); (not key or isinstance(scripts[key], str)) or sys.exit(1); print(key)' "$package_json" "$@"
}
resolved_script() {
  local resolved
  if ! resolved=$(json_script "$@" 2>/dev/null); then
    fail 'package scripts must be strings'
  fi
  printf '%s\n' "$resolved"
}

manager='' manager_error=''
if [[ -n "$package_json" ]]; then
  manager_cursor=$root
  while :; do
    if [[ -f "$manager_cursor/package.json" ]]; then
      if ! package_manager=$(json_field "$manager_cursor/package.json" packageManager 2>/dev/null); then
        fail 'invalid package.json'
      fi
      if [[ -n "$package_manager" ]]; then
        manager=${package_manager%%@*}
        case "$manager" in pnpm|npm|yarn|bun) ;; *) fail 'unsupported package manager' ;; esac
        break
      fi
    fi
    managers=()
    [[ ! -f "$manager_cursor/pnpm-lock.yaml" ]] || managers+=(pnpm)
    [[ ! -f "$manager_cursor/package-lock.json" && ! -f "$manager_cursor/npm-shrinkwrap.json" ]] || managers+=(npm)
    [[ ! -f "$manager_cursor/yarn.lock" ]] || managers+=(yarn)
    [[ ! -f "$manager_cursor/bun.lock" && ! -f "$manager_cursor/bun.lockb" ]] || managers+=(bun)
    if [[ ${#managers[@]} -eq 1 ]]; then
      manager=${managers[0]}
      break
    elif [[ ${#managers[@]} -gt 1 ]]; then
      manager_error='package manager is missing or ambiguous'
      break
    fi
    [[ "$manager_cursor" == / ]] && break
    manager_cursor=$(dirname -- "$manager_cursor")
  done
  [[ -n "$manager" || -n "$manager_error" ]] || manager_error='package manager is missing or ambiguous'
fi

makefile='' justfile='' format_script='' lint_script='' typecheck_script='' test_script=''
if [[ -n "$conventions" ]]; then
  gate_values=$(python3 -c 'import sys,tomllib; data=tomllib.load(open(sys.argv[1], "rb")); gate=data.get("gate", {}); keys=("makefile","justfile","format_script","lint_script","typecheck_script","test_script"); isinstance(gate, dict) or (_ for _ in ()).throw(ValueError()); values=[gate.get(k, "") for k in keys]; all(isinstance(v, str) for v in values) or (_ for _ in ()).throw(ValueError()); print("\x1f".join(values))' "$conventions" 2>/dev/null) || fail 'invalid conventions TOML'
  IFS=$'\x1f' read -r makefile justfile format_script lint_script typecheck_script test_script <<< "$gate_values"
fi

helper_dir=$(cd "${BASH_SOURCE[0]%/*}" 2>/dev/null && pwd) || helper_dir=.
discover() {
  local rc=0 out
  out=$(python3 -I "$helper_dir/gate_discovery.py" --lang typescript --style plain --root "$root" "$@" 2>&1) || rc=$?
  ((rc != 2)) || fail "$out"
  # Any other failure (no python3 3.11+, no helper) means discovery is unavailable: carry on
  # with the package.json rungs rather than failing a repo that never asked for the helper.
  ((rc == 0)) || out=''
  printf '%s\n' "$out"
}
# Print what discovery found, in resolver form, and exit zero. Return when it found no gate.
print_discovered() {
  local found=$1 source_name
  source_name=$(printf '%s\n' "$found" | sed -n 's/^source:[[:space:]]*//p' | head -n 1)
  [[ -n "$source_name" && "$source_name" != none ]] || return 0
  printf 'root: %s\nmanager: %s\n' "$root" "$source_name"
  printf '%s\n' "$found" | sed '/^source:/d'
  exit 0
}

legacy_present=false
[[ -z "$makefile$justfile$format_script$lint_script$typecheck_script$test_script" ]] || legacy_present=true
if $legacy_present && [[ -n "$conventions" ]]; then
  discover --stage explicit --legacy-present >/dev/null
fi

if [[ -n "$justfile" ]]; then
  [[ -z "$makefile$format_script$lint_script$typecheck_script$test_script" ]] || fail 'justfile gate cannot include makefile or script keys'
  case "$justfile" in justfile|Justfile|.justfile) ;; *) fail 'justfile gate must name a same-root justfile, Justfile or .justfile' ;; esac
  [[ -f "$root/$justfile" ]] || fail 'configured justfile is missing'
  command -v just >/dev/null 2>&1 || fail 'justfile gate needs just, which is not on PATH'
  helper_dir=$(cd "${BASH_SOURCE[0]%/*}" 2>/dev/null && pwd) || helper_dir=.
  recipes=$(python3 -I "$helper_dir/justfile_recipes.py" "$root/$justfile" 2>&1) || fail "justfile gate: $(printf '%s' "$recipes" | head -n 1)"
  usable=" $(printf '%s\n' "$recipes" | sed -n 's/^usable:[[:space:]]*//p' | head -n 1) "
  has_recipe() { [[ "$usable" == *" $1 "* ]]; }
  if ! has_recipe lint || ! has_recipe typecheck || ! has_recipe test; then
    fail 'justfile gate is missing required recipes that run without arguments'
  fi
  printf 'root: %s\nmanager: just\n' "$root"
  if has_recipe format; then
    printf 'format: just --justfile %s format\n' "$justfile"
  fi
  for task in lint typecheck test; do
    printf '%s: just --justfile %s %s\n' "$task" "$justfile" "$task"
  done
  exit 0
fi

if [[ -n "$makefile" ]]; then
  [[ -z "$format_script$lint_script$typecheck_script$test_script" ]] || fail 'Makefile gate cannot include script keys'
  [[ "$makefile" == Makefile ]] || fail 'Makefile gate must name a same-root Makefile'
  make_path=$root/$makefile
  [[ -f "$make_path" ]] || fail 'configured Makefile is missing'
  has_target() { awk -F: -v target="$1" '$1 == target { found=1 } END { exit !found }' "$make_path"; }
  if ! has_target lint || ! has_target typecheck || ! has_target test; then
    fail 'Makefile gate is missing required targets'
  fi
  printf 'root: %s\nmanager: make\n' "$root"
  has_target format && printf 'format: make -C . format\n'
  printf 'lint: make -C . lint\ntypecheck: make -C . typecheck\ntest: make -C . test\n'
  exit 0
fi

if ! $legacy_present; then
  # Rung 1: [gate] lint/typecheck/test/format commands. Rung 2: Makefile, justfile, mise, Taskfile.
  [[ -z "$conventions" ]] || print_discovered "$(discover --stage explicit)"
  runner_out=$(discover --stage runners)
  print_discovered "$runner_out"
fi

[[ -n "$package_json" ]] || fail 'no project gate found; add [gate] to typescript-conventions.toml, or a Makefile, justfile, mise task or Taskfile with lint, typecheck and test'
[[ -z "$manager_error" ]] || fail "$manager_error"
if [[ -n "$format_script$lint_script$typecheck_script$test_script" ]]; then
  [[ -n "$lint_script" && -n "$typecheck_script" && -n "$test_script" ]] || fail 'script gate is incomplete'
  for script_name in "$format_script" "$lint_script" "$typecheck_script" "$test_script"; do
    [[ -z "$script_name" || "$script_name" =~ ^[A-Za-z0-9:_-]+$ ]] || fail 'package script name contains unsafe characters'
  done
  found_lint_script=$(resolved_script "$lint_script")
  found_typecheck_script=$(resolved_script "$typecheck_script")
  found_test_script=$(resolved_script "$test_script")
  [[ -n "$found_lint_script" && -n "$found_typecheck_script" && -n "$found_test_script" ]] || fail 'configured package script is missing'
  if [[ -n "$format_script" ]]; then
    found_format_script=$(resolved_script "$format_script")
    [[ -n "$found_format_script" ]] || fail 'configured format script is missing'
  fi
else
  format_script=$(resolved_script format format:check fmt)
  lint_script=$(resolved_script lint)
  typecheck_script=$(resolved_script typecheck type-check)
  test_script=$(resolved_script test)
fi

defaults_used=false
if ! $legacy_present && { [[ -z "$lint_script" ]] || [[ -z "$typecheck_script" ]] || [[ -z "$test_script" ]]; }; then
  # Rung 3: scripts, CI and README evidence, before the generic node_modules/.bin defaults.
  custom=$(discover --stage custom)
  print_discovered "$custom"
  if printf '%s\n' "$custom" | grep -q '^ask:'; then
    printf 'root: %s\nmanager: %s\n' "$root" "$manager"
    printf '%s\n' "$custom"
    exit 0
  fi
  defaults_used=true
fi

format_command='' lint_command='' typecheck_command='' test_command=''
[[ -z "$format_script" ]] || format_command="$manager run $format_script"
if [[ -n "$lint_script" ]]; then lint_command="$manager run $lint_script"; elif [[ -x "$root/node_modules/.bin/eslint" ]]; then lint_command='./node_modules/.bin/eslint .'; fi
if [[ -n "$typecheck_script" ]]; then typecheck_command="$manager run $typecheck_script"; elif [[ -x "$root/node_modules/.bin/tsc" ]]; then typecheck_command='./node_modules/.bin/tsc --noEmit'; fi
if [[ -n "$test_script" ]]; then test_command="$manager run $test_script"; elif [[ -x "$root/node_modules/.bin/vitest" ]]; then test_command='./node_modules/.bin/vitest run'; elif [[ -x "$root/node_modules/.bin/jest" ]]; then test_command='./node_modules/.bin/jest'; fi
if ! { [[ -n "$lint_command" && -n "$typecheck_command" && -n "$test_command" ]]; }; then
  printf '%s\n' "${custom:-}" | sed -n '/^candidate:/p' >&2
  fail 'required lint, typecheck, or test gate is missing'
fi

printf 'root: %s\nmanager: %s\n' "$root" "$manager"
[[ -z "$format_command" ]] || printf 'format: %s\n' "$format_command"
printf 'lint: %s\ntypecheck: %s\ntest: %s\n' "$lint_command" "$typecheck_command" "$test_command"
if $defaults_used; then
  printf '%s\n' "${runner_out:-}" | sed -n '/^note:/p'
  printf 'note: no project gate found; using defaults\n'
  printf '%s\n' "${custom:-}" | sed -n '/^candidate:/p'
fi
