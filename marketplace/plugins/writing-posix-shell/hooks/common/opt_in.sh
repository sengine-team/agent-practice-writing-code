#!/usr/bin/env bash
# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/opt_in.sh.tmpl
# Regenerate with: just hooks
# opt_in.sh <repo_root>
# stdout: enabled|disabled  exit 0; refuse tracked → exit 2
set -euo pipefail
repo="${1:?repo root}"
marker="$repo/.claude/writing-posix-shell-gate.local"
if [[ ! -f "$marker" ]]; then
  echo "disabled"
  exit 0
fi
if git -C "$repo" ls-files --error-unmatch -- ".claude/writing-posix-shell-gate.local" >/dev/null 2>&1; then
  echo "writing-posix-shell gate: refusing tracked opt-in marker (.claude/writing-posix-shell-gate.local)" >&2
  exit 2
fi
echo "enabled"
exit 0
