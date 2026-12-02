#!/usr/bin/env bash
# Prepare the test tools pinned in mise.toml for `just test`.
#
#   test_tools.bash LABEL [COMMAND [ARG...]]
#
# LABEL names the caller in the missing-mise message. The script links the
# shell test tools and fills the offline pnpm store, then runs COMMAND with the
# tools pinned in mise.toml first on PATH and AGENT_PLUGINS_TEST_TOOLS=1 set,
# so a caller can tell it is already inside. With no COMMAND it only prepares.
#
# Temp files go wherever TMPDIR points. The justfile runs this script through
# scripts/with-build-scratch, which gives each run a private TMPDIR on the
# scratch disk named by BUILD_SCRATCH_ROOT in .env.just. The offline pnpm store
# is reused between runs, so it lives in the checkout at .pnpm-store/ unless
# WRITING_TYPESCRIPT_PNPM_STORE already names another place.
set -euo pipefail

label=${1:?usage: test_tools.bash LABEL [COMMAND [ARG...]]}
shift
if ! command -v mise >/dev/null 2>&1; then
  printf '%s needs mise\n' "$label" >&2
  exit 1
fi
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd -- "$root"
# Put the pinned tools' own folders first on PATH. mise exec is not used: it
# keeps an inherited PATH order, so a system node in /usr/bin could win, and it
# may put mise's shims folder ahead of /usr/bin, where a shim for a tool pinned
# only in another mise environment fails.
mise install --quiet
bins=$(mise bin-paths)
PATH=$(paste -sd: <<<"$bins"):$PATH
export PATH
export WRITING_TYPESCRIPT_PNPM_STORE=${WRITING_TYPESCRIPT_PNPM_STORE:-$root/.pnpm-store/writing-typescript}

bash scripts/provision_shell_tools.bash
bash scripts/warm_pnpm_store.bash
if (($# > 0)); then
  export AGENT_PLUGINS_TEST_TOOLS=1
  exec "$@"
fi
