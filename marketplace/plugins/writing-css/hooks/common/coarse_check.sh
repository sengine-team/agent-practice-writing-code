#!/usr/bin/env bash
set -euo pipefail
# An advisory hook never blocks the host, but it says when it broke.
trap 'printf "writing-css hook: %s stopped at line %d (exit %d)\n" "${0##*/}" "$LINENO" "$?" >&2; exit 0' ERR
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
  gate_status=0
  out="$(bash "$gate" --run "$repo" "$path" 2>&1)" || gate_status=$?
  # Exit 1 with output is a finding. Any other failure means the check did not finish.
  if [[ "$gate_status" -gt 1 || ("$gate_status" -eq 1 && -z "$out") ]]; then
    printf 'writing-css hook: the gate exited %d; %s was not fully checked\n' "$gate_status" "$path" >&2
  fi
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
