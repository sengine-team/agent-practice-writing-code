#!/usr/bin/env bash
# Prepare the test tools pinned in mise.toml for `just test`.
#
#   test_tools.bash LABEL [COMMAND [ARG...]]
#
# LABEL names the caller in the missing-mise message. The script links the
# shell test tools, fills the offline pnpm store, and installs the writing-css
# stylelint and biome lockfile when those binaries are missing, then runs
# COMMAND with the tools pinned in mise.toml first on PATH and
# AGENT_PLUGINS_TEST_TOOLS=1 set, so a caller can tell it is already inside.
# With no COMMAND it only prepares.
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
# Put the pinned tools' own folders first on PATH, and mise's shims folder
# last. mise exec is not used: it keeps an inherited PATH order, so a system
# node in /usr/bin could win. mise makes a shim for every tool it has
# installed, including the conda Bash 4.4 that provision_shell_tools.bash
# installs, and with mise 2026.12.2 that bash shim fails with "No version is
# set for shim: bash" in the tests that run bash with a trimmed environment.
# Tools that only a shim provides, such as uv in a shell without mise
# activated, still resolve from the end of PATH.
mise install --quiet
bins=$(mise bin-paths)
data=${MISE_DATA_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/mise}
shims=${data%/}/shims
kept=()
had_shims=false
IFS=: read -r -a entries <<<"$PATH"
for entry in "${entries[@]}"; do
	if [[ $entry == "$shims" ]]; then
		had_shims=true
	else
		kept+=("$entry")
	fi
done
if [[ $had_shims == true ]]; then
	kept+=("$shims")
fi
PATH=$(paste -sd: <<<"$bins"):$(
	IFS=:
	printf '%s' "${kept[*]}"
)
export PATH
export WRITING_TYPESCRIPT_PNPM_STORE=${WRITING_TYPESCRIPT_PNPM_STORE:-$root/.pnpm-store/writing-typescript}

bash scripts/provision_shell_tools.bash
bash scripts/warm_pnpm_store.bash
css_skill="$root/marketplace/plugins/writing-css/skills/writing-css"
css_stylelint="$css_skill/node_modules/.bin/stylelint"
css_biome="$css_skill/node_modules/.bin/biome"
if [[ ! -x $css_stylelint || ! -x $css_biome ]]; then
	if ! command -v npm >/dev/null 2>&1; then
		printf '%s needs npm to install writing-css stylelint and biome\n' "$label" >&2
		exit 1
	fi
	if ! npm ci --prefix "$css_skill"; then
		printf '%s: npm ci failed in %s\n' "$label" "$css_skill" >&2
		exit 1
	fi
	if [[ ! -x $css_stylelint || ! -x $css_biome ]]; then
		printf '%s: writing-css stylelint and biome are still missing after npm ci\n' "$label" >&2
		exit 1
	fi
fi
if (($# > 0)); then
	export AGENT_PLUGINS_TEST_TOOLS=1
	exec "$@"
fi
