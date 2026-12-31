#!/usr/bin/env bash
# Link the mise-pinned shell test tools into .superpowers/shell-tools/bin.
#
# The writing-bash and writing-posix-shell tests look for their tools in that
# folder, often with PATH cut down to it plus /usr/bin and /bin, so tools that
# mise puts on PATH are not enough. Versions live in mise.toml and, for Bash
# 4.4, mise.shell-tools.toml. `just test` runs this before the suite.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd -- "$root"
tools="$root/.superpowers/shell-tools"
bin="$tools/bin"

fail() {
	printf 'provision_shell_tools: %s\n' "$1" >&2
	exit 1
}

# An old checkout may hold a link to a folder that no longer exists. Remove
# only such dangling links; anything else that is not a directory stops here.
for dir in "$tools" "$bin"; do
	if [[ -L $dir && ! -e $dir ]]; then
		rm -- "$dir"
	fi
	if [[ -e $dir && ! -d $dir ]]; then
		fail "$dir exists and is not a directory"
	fi
	mkdir -p -- "$dir"
done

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

fingerprint=$(
	{
		printf 'mise_data=%s|xdg=%s|home=%s\n' \
			"${MISE_DATA_DIR:-}" "${XDG_DATA_HOME:-}" "${HOME:-}"
		cat -- "$root/mise.toml" "$root/mise.shell-tools.toml"
	} | hash_stdin
)
stamp="$tools/.provision-shell-tools.stamp"
if [[ -f $stamp && $(<"$stamp") == "$fingerprint" ]]; then
	all_ready=true
	for name in bats shellcheck shellspec shfmt bash44; do
		if [[ ! -L $bin/$name || ! -x $bin/$name ]]; then
			all_ready=false
			break
		fi
	done
	if [[ $all_ready == true ]]; then
		exit 0
	fi
fi

MISE_ENV=shell-tools mise install --quiet

link() {
	local name=$1 target=$2
	[[ -x $target ]] || fail "$name not found at $target"
	if [[ -e $bin/$name && ! -L $bin/$name ]]; then
		fail "$bin/$name is a real file or directory; move it aside first"
	fi
	ln -sfn -- "$target" "$bin/$name"
}

for tool in bats shellcheck shellspec shfmt; do
	target=$(mise which "$tool")
	link "$tool" "$target"
done
bash_root=$(MISE_ENV=shell-tools mise where conda:bash)
link bash44 "$bash_root/bin/bash"

stamp_tmp=$(mktemp -- "$tools/.provision-shell-tools.stamp.XXXXXX")
printf '%s\n' "$fingerprint" >"$stamp_tmp"
mv -f -- "$stamp_tmp" "$stamp"
