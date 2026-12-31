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
# through `mise exec`, which supplies the pinned pnpm. Lifecycle scripts
# are not run; the tests need only the downloaded packages.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
toolchains="$root/marketplace/plugins/writing-typescript/tests/toolchains"

hash_stdin() {
	if command -v sha256sum >/dev/null 2>&1; then
		local out
		out=$(sha256sum)
		printf '%s\n' "${out%% *}"
	elif command -v shasum >/dev/null 2>&1; then
		local out
		out=$(shasum -a 256)
		printf '%s\n' "${out%% *}"
	else
		python3 -c 'import hashlib, sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())'
	fi
}

if [[ -n ${WRITING_TYPESCRIPT_PNPM_STORE:-} ]]; then
	store=$WRITING_TYPESCRIPT_PNPM_STORE
else
	# Python's tempfile.gettempdir() is how the tests pick the default store's parent.
	tempdir=$(python3 -c 'import tempfile; print(tempfile.gettempdir())')
	store=$tempdir/writing-typescript-pnpm-store
fi

shopt -s nullglob
toolchain_dirs=()
for toolchain in "$toolchains"/*/; do
	toolchain=${toolchain%/}
	[[ -f $toolchain/pnpm-lock.yaml ]] || continue
	toolchain_dirs+=("$toolchain")
done
count=${#toolchain_dirs[@]}
if ((count == 0)); then
	printf 'warm_pnpm_store: no toolchains found under %s\n' "$toolchains" >&2
	exit 1
fi

pnpm_bin=$(command -v pnpm 2>/dev/null || true)
pnpm_pin=$(grep -E '^[[:space:]]*pnpm[[:space:]]*=' "$root/mise.toml" 2>/dev/null || true)
fingerprint=$(
	{
		printf 'pnpm_bin=%s\n' "$pnpm_bin"
		printf 'pnpm_pin=%s\n' "$pnpm_pin"
		printf 'count=%d\n' "$count"
		for toolchain in "${toolchain_dirs[@]}"; do
			printf 'toolchain=%s\n' "${toolchain##*/}"
			if [[ -f $toolchain/package.json ]]; then
				printf 'package.json='
				hash_stdin <"$toolchain/package.json"
			fi
			printf 'pnpm-lock.yaml='
			hash_stdin <"$toolchain/pnpm-lock.yaml"
		done
	} | hash_stdin
)

stamp="$store/.warm-pnpm-store.stamp"
has_store_dir=false
if [[ -f $stamp ]]; then
	for entry in "$store"/v*; do
		if [[ -d $entry ]]; then
			has_store_dir=true
			break
		fi
	done
fi
if [[ $has_store_dir == true && $(<"$stamp") == "$fingerprint" ]]; then
	printf 'warm_pnpm_store: %d toolchains ready in %s (cached)\n' "$count" "$store"
	exit 0
fi

mkdir -p -- "$store"
if [[ -z ${tempdir:-} ]]; then
	tempdir=${TMPDIR:-$(python3 -c 'import tempfile; print(tempfile.gettempdir())')}
fi
work=$(mktemp -d -- "$tempdir/warm-pnpm-store.XXXXXX")
trap 'rm -rf -- "$work"' EXIT

for toolchain in "${toolchain_dirs[@]}"; do
	name=${toolchain##*/}
	project="$work/$name"
	mkdir -p -- "$project"
	cp -- "$toolchain/package.json" "$toolchain/pnpm-lock.yaml" "$project/"
	if ! (cd -- "$project" && pnpm install --frozen-lockfile \
		--prefer-offline --ignore-scripts --store-dir "$store") \
		>"$work/$name.log" 2>&1; then
		printf 'warm_pnpm_store: toolchain %s failed to install:\n' "$name" >&2
		cat -- "$work/$name.log" >&2
		exit 1
	fi
done

stamp_tmp=$(mktemp -- "$store/.warm-pnpm-store.stamp.XXXXXX")
printf '%s\n' "$fingerprint" >"$stamp_tmp"
mv -f -- "$stamp_tmp" "$stamp"
printf 'warm_pnpm_store: %d toolchains ready in %s\n' "$count" "$store"
