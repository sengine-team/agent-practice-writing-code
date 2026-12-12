#!/usr/bin/env bash
set -euo pipefail
repo="${1:?repo root}"
marker="$repo/.claude/writing-css-gate.local"
if [[ ! -f "$marker" ]]; then
  echo "disabled"
  exit 0
fi
if ! command -v git >/dev/null 2>&1 || ! git -C "$repo" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "writing-css gate: cannot confirm opt-in marker is untracked" >&2
  exit 2
fi
if git -C "$repo" ls-files --error-unmatch -- ".claude/writing-css-gate.local" >/dev/null 2>&1; then
  echo "writing-css gate: refusing tracked opt-in marker (.claude/writing-css-gate.local)" >&2
  exit 2
fi
echo "enabled"
exit 0
