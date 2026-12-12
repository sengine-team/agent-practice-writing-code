#!/usr/bin/env bash
# resolve_gate.sh — print the writing-cpp gate for a project dir, check it read-only, or run it.
#
#   resolve_gate.sh <dir>                  print the resolved gate (stable contract output)
#   resolve_gate.sh --run <dir> [file...]  read-only: clang-format check, check_suppressions.sh,
#                                          clang-tidy, and strict-ast.query on the named files,
#                                          or every tracked C++ file. Never runs cmake, ninja,
#                                          make or ctest, so hooks may call it.
#   resolve_gate.sh --full <dir>           run format, lint, suppressions, AST checks, and test
#   resolve_gate.sh --cpp-file <dir> <file>
#                                          exit 0 when <file> counts as C++, 1 when it does not.
#                                          A .h file counts when the compile database has a C++
#                                          entry for it or a .cpp, .cc or .cxx sits beside it.
#   Exit 0 clean, 1 a check failed, 2 the check could not run. --run exits 2, never 0, when
#   there is no compile_commands.json, a tool cannot run, or the database was written by GCC
#   with options clang-tidy cannot read. A named header is tidied through a translation unit that
#   includes it; with none, --run prints a `note:` and exits 2, because that check was not made.
#   A named .h file that is not C++ gets a `note:` and exit 0, because the gate owes it no check.
#
# LADDER (first match wins), print mode. gate_discovery.py walks the shared rungs:
#   1. [gate] in cpp-conventions.toml (root or a parent, up to the git root): commands, a named
#      Makefile or justfile, or configure_preset, build_preset and test_preset.
#   2. Runners: a Makefile with lint and test targets (one CMake generated is skipped), a
#      justfile, mise tasks, a Taskfile, then CMake presets that are all named gate. A bare
#      `format` or `fmt` target is never taken as the format check, because it usually
#      rewrites files; only check-style names count. Presets are read from CMakePresets.json and
#      never guessed: when presets exist but none qualify, the resolver prints `candidate:`
#      lines and an `ask:` line and no commands.
#   3. Scripts named like lint/test under scripts/, bin/ or tools/. CI files and README
#      commands are reported as `candidate:` lines only, with a note that CI may differ.
#   4. Generic defaults (cpp_gate.py): a clang++ configure that exports compile_commands.json,
#      the build, run-clang-tidy, and ctest --no-tests=error, with
#      `note: no project gate found; using defaults`.
#
# PROJECT RULES WIN (cpp_gate.py). Files under a project .clang-tidy run without --config-file
# and without a forced -warnings-as-errors; files with none run with the shipped
# strict-tidy.yaml. The `config:` line reports what governed the run, and `note: weak-gate:`
# lines say when a project rule makes the gate weak. Nothing here edits a project file.
set -euo pipefail

mode="print"
case "${1:-}" in
  --run)
    mode="run"
    shift
    ;;
  --full)
    mode="full"
    shift
    ;;
  --cpp-file)
    mode="cpp-file"
    shift
    ;;
esac

dir="${1:-}"
if [ -z "$dir" ]; then
  echo "usage: resolve_gate.sh [--run <dir> [file...] | --full <dir> | <dir>]" >&2
  exit 2
fi
shift
if [ ! -d "$dir" ]; then
  echo "resolve_gate.sh: no such directory: $dir" >&2
  exit 2
fi
if [ "$mode" != "run" ] && [ "$mode" != "cpp-file" ] && [ "$#" -gt 0 ]; then
  echo "resolve_gate.sh: only --run takes file arguments" >&2
  exit 2
fi

# Builtins only: tests strip external tools such as dirname from PATH.
script_path="${BASH_SOURCE[0]}"
case "$script_path" in */*) script_dir="$(cd "${script_path%/*}" && pwd)" ;; *) script_dir="$(pwd)" ;; esac
root="$(cd "$dir" && pwd)"
helper="$script_dir/cpp_gate.py"
discovery_py="$script_dir/gate_discovery.py"

if ! command -v python3 >/dev/null 2>&1 || [ ! -f "$helper" ]; then
  if [ "$mode" != "print" ]; then
    echo "resolve_gate.sh: python3 3.11+ and cpp_gate.py are needed to check C++" >&2
    exit 2
  fi
  echo "source: cmake"
  echo "lint: cmake -S . -B build/gate -G Ninja -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DCMAKE_CXX_COMPILER=clang++ && cmake --build build/gate && run-clang-tidy -p build/gate -quiet"
  echo "test: ctest --test-dir build/gate --output-on-failure --no-tests=error"
  echo "note: gate discovery could not run (python3 3.11+ and gate_discovery.py are needed)"
  echo "note: no project gate found; using defaults"
  exit 0
fi

if [ "$mode" = "run" ] || [ "$mode" = "cpp-file" ]; then
  exec python3 -I "$helper" "$mode" --root "$root" --skill-dir "$script_dir" -- "$@"
fi

discovery=''
discovery_rc=0
if [ -f "$discovery_py" ]; then
  discovery="$(python3 -I "$discovery_py" --lang cpp --style plain --root "$root" 2>&1)" || discovery_rc=$?
else
  discovery_rc=127
fi
if [ "$discovery_rc" -eq 2 ]; then
  echo "resolve_gate.sh: $discovery" >&2
  exit 2
fi
printf '%s\n' "$discovery" |
  python3 -I "$helper" "$mode" --root "$root" --skill-dir "$script_dir" \
    --discovery-status "$discovery_rc"
