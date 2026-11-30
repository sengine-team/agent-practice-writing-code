#!/usr/bin/env bash
# has_cpp_config.sh <path> [<bound>]
# Walk up from <path> looking for a C++ project marker and print the project root. Exit 1 and
# print nothing when there is none.
#
# Build markers: CMakeLists.txt, compile_commands.json, meson.build.
# Style markers: .clang-tidy, .clang-format.
#
# A nested .clang-tidy or CMakeLists.txt (add_subdirectory) sits below the directory that owns
# the build and its compile database, so the root is the TOPMOST build marker at or below
# <bound> (the git top level, when the caller has one). With no build marker the root is the
# nearest style marker. With no <bound> the walk stops at the first directory that has any marker.
set -euo pipefail
path="${1:?path}"
bound="${2:-}"
if [[ -d "$path" ]]; then
  dir="$(cd "$path" && pwd)"
else
  dir="$(cd "$(dirname -- "$path")" && pwd)"
fi
[[ -n "$bound" ]] && bound="$(cd "$bound" && pwd)"

_has_build() {
  [[ -f "$1/CMakeLists.txt" || -f "$1/compile_commands.json" || -f "$1/meson.build" ]]
}
_has_style() {
  [[ -f "$1/.clang-tidy" || -f "$1/.clang-format" ]]
}

build_root=""
style_root=""
while :; do
  if _has_build "$dir"; then
    build_root="$dir"
    [[ -z "$bound" ]] && break
  elif _has_style "$dir" && [[ -z "$style_root" ]]; then
    style_root="$dir"
    [[ -z "$bound" ]] && break
  fi
  [[ -n "$bound" && "$dir" == "$bound" ]] && break
  parent="$(dirname -- "$dir")"
  [[ "$parent" == "$dir" ]] && break
  dir="$parent"
done

if [[ -n "$build_root" ]]; then
  echo "$build_root"
elif [[ -n "$style_root" ]]; then
  echo "$style_root"
else
  exit 1
fi
