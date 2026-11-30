#!/usr/bin/env bash
# Prepare the test tools pinned in mise.toml for `just test`.
#
#   test_tools.bash LABEL [COMMAND [ARG...]]
#
# LABEL names the caller in the missing-mise message. The script links the
# shell test tools and fills the offline pnpm store, then runs COMMAND under
# $MISE_EXEC (default `mise exec --`), with AGENT_PLUGINS_TEST_TOOLS=1 set so a
# caller can tell it is already inside. With no COMMAND it only prepares.
#
# Set AGENT_PLUGINS_SCRATCH_ROOT to place temp files under an existing scratch
# directory when TMPDIR is unset. The scratch subdirectory uses mode 2775 so
# test containers can read it.
# It is a TMPDIR, not a pytest --basetemp: pytest wipes its basetemp at start,
# so components running side by side would delete each other's files, while
# each pytest run makes its own numbered folder inside a shared TMPDIR.
# An unusable configured scratch root falls back to the system default with a note.
set -euo pipefail

label=${1:?usage: test_tools.bash LABEL [COMMAND [ARG...]]}
shift
if ! command -v mise >/dev/null 2>&1; then
  printf '%s needs mise\n' "$label" >&2
  exit 1
fi
read -r -a wrapper <<<"${MISE_EXEC-mise exec --}"
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd -- "$root"
default_tmpdir() {
  [[ -z ${TMPDIR:-} && -n ${AGENT_PLUGINS_SCRATCH_ROOT:-} ]] || return 0
  local root=$AGENT_PLUGINS_SCRATCH_ROOT
  local dir=$root/pytest-agent-practice-writing-code
  if [[ -d $root && -w $root ]] && (umask 0002 && { [[ -d $dir ]] || mkdir -m 2775 -- "$dir"; }) 2>/dev/null && [[ -w $dir ]]; then
    export TMPDIR=$dir
  else
    printf '%s: %s is missing or not writable; temp files use the system default\n' "$label" "$root" >&2
  fi
}

"${wrapper[@]}" bash scripts/provision_shell_tools.bash
default_tmpdir
"${wrapper[@]}" bash scripts/warm_pnpm_store.bash
if (($# > 0)); then
  export AGENT_PLUGINS_TEST_TOOLS=1
  exec "${wrapper[@]}" "$@"
fi
