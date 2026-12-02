#!/usr/bin/env bash
# Fill the offline pnpm store that the writing-typescript document tests read.
#
# Those tests install each pinned toolchain with `pnpm install --offline` from
# $WRITING_TYPESCRIPT_PNPM_STORE, or <tempdir>/writing-typescript-pnpm-store
# when that is unset, and skip when the store or pnpm's
# metadata cache lacks a package. This script installs every toolchain under
# marketplace/plugins/writing-typescript/tests/toolchains once with network
# access into that same store, so the tests run instead of skipping. It is
# safe to repeat: packages already in the store are reused. `just test` runs it
# through `mise exec`, which supplies corepack. Lifecycle scripts
# are not run; the tests need only the downloaded packages.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
toolchains="$root/marketplace/plugins/writing-typescript/tests/toolchains"
# Python's tempfile.gettempdir() is how the tests pick the default store's parent.
tempdir=$(python3 -c 'import tempfile; print(tempfile.gettempdir())')
store=${WRITING_TYPESCRIPT_PNPM_STORE:-$tempdir/writing-typescript-pnpm-store}
mkdir -p -- "$store"

work=$(mktemp -d -- "$tempdir/warm-pnpm-store.XXXXXX")
trap 'rm -rf -- "$work"' EXIT

shopt -s nullglob
count=0
for toolchain in "$toolchains"/*/; do
	toolchain=${toolchain%/}
	name=${toolchain##*/}
	[[ -f $toolchain/pnpm-lock.yaml ]] || continue
	project="$work/$name"
	mkdir -p -- "$project"
	cp -- "$toolchain/package.json" "$toolchain/pnpm-lock.yaml" "$project/"
	if ! (cd -- "$project" && corepack pnpm install --frozen-lockfile \
		--prefer-offline --ignore-scripts --store-dir "$store") \
		>"$work/$name.log" 2>&1; then
		printf 'warm_pnpm_store: toolchain %s failed to install:\n' "$name" >&2
		cat -- "$work/$name.log" >&2
		exit 1
	fi
	count=$((count + 1))
done
if ((count == 0)); then
	printf 'warm_pnpm_store: no toolchains found under %s\n' "$toolchains" >&2
	exit 1
fi
printf 'warm_pnpm_store: %d toolchains ready in %s\n' "$count" "$store"
