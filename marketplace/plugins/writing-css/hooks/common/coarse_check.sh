#!/usr/bin/env bash
set -euo pipefail
trap 'exit 0' ERR
here="$(cd "$(dirname "$0")" && pwd)"
payload="$(cat)"
session="$(printf '%s' "$payload" | sed -n 's/.*"session_id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
if [[ -z "$session" ]]; then
  session="$(printf '%s' "$payload" | sed -n 's/.*"sessionId"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
fi
[[ -n "$session" ]] || session="session"
session="${session//[^A-Za-z0-9._-]/_}"
repo="$(pwd)"
cursor="$repo"
while :; do
  if [[ -e "$cursor/.git" ]]; then
    repo="$cursor"
    break
  fi
  [[ "$cursor" == / ]] && break
  cursor="$(dirname "$cursor")"
done
marker="$repo/.claude/writing-css-gate.local"
[[ -f "$marker" ]] || exit 0
command -v git >/dev/null 2>&1 || exit 0
git -C "$repo" rev-parse --is-inside-work-tree >/dev/null 2>&1 || exit 0
if git -C "$repo" ls-files --error-unmatch -- ".claude/writing-css-gate.local" >/dev/null 2>&1; then
  exit 0
fi
repo_key="$(printf '%s' "$repo" | sha256sum | awk '{print $1}')"
state="${TMPDIR:-/tmp}/writing-css-$(id -u)/${repo_key}-${session}.txt"
[[ -f "$state" ]] || exit 0
gate="$here/../../skills/writing-css/resolve_gate.sh"
findings=""
while IFS= read -r path; do
  [[ -f "$path" ]] || continue
  out="$(bash "$gate" --run "$repo" "$path" 2>&1 || exit 0)"
  if [[ -n "$out" ]]; then
    findings+="$out"$'\n'
  fi
done < "$state"
rm -f "$state"
[[ -n "$findings" ]] || exit 0
escaped="${findings//\\/\\\\}"
escaped="${escaped//\"/\\\"}"
escaped="${escaped//$'\n'/\\n}"
printf '{"hookSpecificOutput":{"hookEventName":"Stop","additionalContext":"%s"}}\n' "$escaped"
exit 0
