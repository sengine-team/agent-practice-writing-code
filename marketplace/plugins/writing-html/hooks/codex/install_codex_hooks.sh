#!/usr/bin/env bash
# Install writing-html Codex agents. Plugin-native hooks stay in the plugin.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
plugin_root="$(cd "$here/../.." && pwd)"
agents_dir="${CODEX_HOME:-$HOME/.codex}/agents"
uninstall=0
while [[ $# -gt 0 ]]; do
	case "$1" in
	--plugin-root)
		plugin_root="$(cd "$2" && pwd)"
		shift 2
		;;
	--uninstall)
		uninstall=1
		shift
		;;
	-h | --help)
		printf '%s\n' 'install_codex_hooks.sh [--plugin-root PATH] [--uninstall]'
		exit 0
		;;
	*)
		printf 'unknown arg: %s\n' "$1" >&2
		exit 2
		;;
	esac
done
mkdir -p "$agents_dir"
for role in html-implementer html-reviewer; do
	src="$plugin_root/agents/${role}.toml"
	dst="$agents_dir/${role}.toml"
	if [[ "$uninstall" -eq 1 ]]; then
		rm -f "$dst"
		continue
	fi
	[[ -f "$src" ]] || {
		printf 'missing %s\n' "$src" >&2
		exit 1
	}
	cp "$src" "$dst"
done
if [[ "$uninstall" -eq 1 ]]; then
	printf 'uninstalled writing-html Codex agents from %s\n' "$agents_dir"
else
	printf 'installed writing-html Codex agents into %s\n' "$agents_dir"
fi
