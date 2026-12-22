#!/usr/bin/env bash
# Install writing-html into ~/.grok/hooks/ (global, always trusted).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
plugin_root="$(cd "$here/../.." && pwd)"
hooks_dir="${GROK_HOME:-$HOME/.grok}/hooks"
uninstall=0
name="writing-html-gate.json"
while [[ $# -gt 0 ]]; do
	case "$1" in
	--plugin-root)
		plugin_root="$(cd "$2" && pwd)"
		shift 2
		;;
	--hooks-dir)
		hooks_dir="$2"
		shift 2
		;;
	--uninstall)
		uninstall=1
		shift
		;;
	-h | --help)
		printf '%s\n' 'install_grok_hooks.sh [--plugin-root PATH] [--hooks-dir PATH] [--uninstall]'
		exit 0
		;;
	*)
		printf 'unknown arg: %s\n' "$1" >&2
		exit 2
		;;
	esac
done
template="$here/writing-html-gate.json"
target="$hooks_dir/$name"
[[ -f "$template" ]] || {
	printf 'missing %s\n' "$template" >&2
	exit 1
}
if [[ "$uninstall" -eq 1 ]]; then
	rm -f "$target"
	printf 'uninstalled %s\n' "$target"
	exit 0
fi
mkdir -p "$hooks_dir"
python3 -I - "$template" "$target" "$plugin_root" <<'PY'
import pathlib
import sys

template, target, root = sys.argv[1:4]
text = pathlib.Path(template).read_text(encoding="utf-8").replace("__PLUGIN_ROOT__", root)
pathlib.Path(target).write_text(text, encoding="utf-8")
PY
printf 'installed %s\n' "$target"
