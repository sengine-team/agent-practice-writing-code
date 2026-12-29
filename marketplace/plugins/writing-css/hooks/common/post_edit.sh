#!/usr/bin/env bash
set -euo pipefail
# An advisory hook never blocks the host, but it says when it broke.
trap 'printf "writing-css hook: %s stopped at line %d (exit %d)\n" "${0##*/}" "$LINENO" "$?" >&2; exit 0' ERR
here="$(cd "$(dirname "$0")" && pwd)"
payload="$(cat)"
path="$(printf '%s' "$payload" | sed -n 's/.*"file_path"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
if [[ -z "$path" ]]; then
  path="$(printf '%s' "$payload" | sed -n 's/.*"path"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
fi
lower="${path,,}"
[[ -n "$path" && -f "$path" && "$lower" == *.css ]] || exit 0
dir="$(cd "$(dirname "$path")" && pwd)"
repo=""
cursor="$dir"
while :; do
  if [[ -e "$cursor/.git" ]]; then
    repo="$cursor"
    break
  fi
  [[ "$cursor" == / ]] && break
  cursor="$(dirname "$cursor")"
done
[[ -n "$repo" ]] || exit 0
marker="$repo/.claude/writing-css-gate.local"
[[ -f "$marker" ]] || exit 0
command -v git >/dev/null 2>&1 || exit 0
git -C "$repo" rev-parse --is-inside-work-tree >/dev/null 2>&1 || exit 0
if git -C "$repo" ls-files --error-unmatch -- ".claude/writing-css-gate.local" >/dev/null 2>&1; then
  exit 0
fi
session="$(printf '%s' "$payload" | sed -n 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
if [[ -z "$session" ]]; then
  session="$(printf '%s' "$payload" | sed -n 's/.*"sessionId"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
fi
[[ -n "$session" ]] || session="session"
session="${session//[^A-Za-z0-9._-]/_}"
repo_key="$(printf '%s' "$repo" | sha256sum | awk '{print $1}')"
state_dir="${TMPDIR:-/tmp}/writing-css-$(id -u)"
mkdir -p "$state_dir"
chmod 700 "$state_dir"
printf '%s\n' "$path" >> "$state_dir/${repo_key}-${session}.txt"
awk_status=0
findings="$(awk -f "$here/css_fast_check.awk" "$path")" || awk_status=$?
if [[ "$awk_status" -ne 0 ]]; then
  printf 'writing-css hook: css_fast_check.awk exited %d; %s was not fully checked\n' "$awk_status" "$path" >&2
fi
[[ -n "$findings" ]] || exit 0
escaped="${findings//\\/\\\\}"
escaped="${escaped//\"/\\\"}"
escaped="${escaped//$'\n'/\\n}"
printf '{"hookSpecificOutput":{"hookEventName":"PostToolUse","additionalContext":"%s"}}\n' "$escaped"
exit 0
