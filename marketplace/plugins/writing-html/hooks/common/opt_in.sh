#!/usr/bin/env bash
# opt_in.sh <repo_root>
# stdout: enabled|disabled  exit 0; refuse tracked → exit 2
set -euo pipefail
repo="${1:?repo root}"
marker="$repo/.claude/writing-html-gate.local"
if [[ ! -f "$marker" ]]; then
	echo "disabled"
	exit 0
fi
if git -C "$repo" ls-files --error-unmatch -- ".claude/writing-html-gate.local" >/dev/null 2>&1; then
	echo "writing-html gate: refusing tracked opt-in marker (.claude/writing-html-gate.local)" >&2
	exit 2
fi
echo "enabled"
exit 0
