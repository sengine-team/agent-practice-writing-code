#!/usr/bin/env bash
# Advisory PostToolUse check. It never fixes files and always exits zero.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
ledger="${WRITING_TYPESCRIPT_TOUCH_LEDGER:-$here/ts_touch_ledger.py}"
input="$(cat)"
file_path="$(python3 -c '
import json,sys
try: data=json.load(sys.stdin)
except Exception: raise SystemExit(0)
value=data.get("tool_input", {}).get("file_path") if isinstance(data, dict) else None
if isinstance(value, str) and "\0" not in value: print(value, end="")
' <<<"$input" 2>/dev/null)" || exit 0
case "$file_path" in *.ts|*.tsx|*.mts|*.cts) ;; *) exit 0 ;; esac
[[ -f "$file_path" ]] || exit 0
abs="$(python3 -c '
import sys
from pathlib import Path
try: print(Path(sys.argv[1]).resolve(strict=True), end="")
except (OSError, RuntimeError): raise SystemExit(1)
' "$file_path" 2>/dev/null)" || exit 0
hook_cwd="$(pwd -P 2>/dev/null || pwd)"
repo=""
repo_candidate=""
hook_repo=""
hook_repo_candidate=""
if hook_repo_candidate="$(git -C "$hook_cwd" rev-parse --show-toplevel 2>/dev/null)"; then
  hook_repo="$hook_repo_candidate"
fi
if repo_candidate="$(git -C "$(dirname -- "$abs")" rev-parse --show-toplevel 2>/dev/null)"; then
  [[ -n "$hook_repo" && "$repo_candidate" == "$hook_repo" ]] || exit 0
  repo="$hook_repo"
elif [[ -z "$hook_repo" && ( "$hook_cwd" == / || "$abs" == "$hook_cwd" || "$abs" == "$hook_cwd/"* ) ]]; then
  repo="$hook_cwd"
else
  exit 0
fi

# Record every eligible edit before the optional lint advisory.
[[ ! -f "$ledger" ]] || printf '%s' "$input" | python3 "$ledger" record "$repo" >/dev/null 2>&1 || true
state="$(bash "$here/opt_in.sh" "$repo" 2>/dev/null)" || exit 0
[[ "$state" == enabled ]] || exit 0
bash "$here/has_ts_config.sh" "$abs" || exit 0

package_root="$(dirname -- "$abs")"
while [[ ! -f "$package_root/package.json" ]]; do
  parent="$(dirname -- "$package_root")"
  [[ "$parent" != "$package_root" ]] || exit 0
  package_root="$parent"
done
eslint="$package_root/node_modules/.bin/eslint"
[[ -x "$eslint" && -f "$eslint" ]] || exit 0
rc=0
out="$(cd "$package_root" && "$eslint" --no-error-on-unmatched-pattern "$abs" 2>&1)" || rc=$?
[[ "$rc" -eq 1 ]] || exit 0
python3 - "$out" <<'PY'
import json
import sys

context = (
    "writing-typescript ESLint advisory (no fixes):\n"
    + sys.argv[1].rstrip()
    + "\nHooks never satisfy DONE. Run lint + type-check + scoped tests. "
    "Hook silence is unknown, not green."
)
print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": context}}))
PY
exit 0
