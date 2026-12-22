#!/usr/bin/env bash
# Advisory PostToolUse check. It never fixes files and always exits zero.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
if [[ -f "$here/hook_debug.sh" ]]; then
  # shellcheck source=hook_debug.sh
  source "$here/hook_debug.sh"
else
  hook_debug() { return 0; }
fi
ledger="${WRITING_TYPESCRIPT_TOUCH_LEDGER:-$here/ts_touch_ledger.py}"
input="$(cat)"
file_path="$(python3 -c '
import json,sys
try: data=json.load(sys.stdin)
except Exception: raise SystemExit(0)
value=data.get("tool_input", {}).get("file_path") if isinstance(data, dict) else None
if isinstance(value, str) and "\0" not in value: print(value, end="")
' <<<"$input" 2>/dev/null)" || {
  hook_debug "skip: could not read the edited path"
  exit 0
}
if [[ -z "$file_path" ]]; then
  hook_debug "skip: no file_path in hook input"
  exit 0
fi
case "$file_path" in
  *.ts|*.tsx|*.mts|*.cts) ;;
  *)
    hook_debug "skip: not a TypeScript file ($file_path)"
    exit 0
    ;;
esac
if [[ ! -f "$file_path" ]]; then
  hook_debug "skip: file does not exist ($file_path)"
  exit 0
fi
abs="$(python3 -c '
import sys
from pathlib import Path
try: print(Path(sys.argv[1]).resolve(strict=True), end="")
except (OSError, RuntimeError): raise SystemExit(1)
' "$file_path" 2>/dev/null)" || {
  hook_debug "skip: could not resolve $file_path"
  exit 0
}
hook_cwd="$(pwd -P 2>/dev/null || pwd)"
repo=""
repo_candidate=""
hook_repo=""
hook_repo_candidate=""
if hook_repo_candidate="$(git -C "$hook_cwd" rev-parse --show-toplevel 2>/dev/null)"; then
  hook_repo="$hook_repo_candidate"
fi
if repo_candidate="$(git -C "$(dirname -- "$abs")" rev-parse --show-toplevel 2>/dev/null)"; then
  if [[ -z "$hook_repo" || "$repo_candidate" != "$hook_repo" ]]; then
    hook_debug "skip: path outside project ($abs)"
    exit 0
  fi
  repo="$hook_repo"
elif [[ -z "$hook_repo" && ( "$hook_cwd" == / || "$abs" == "$hook_cwd" || "$abs" == "$hook_cwd/"* ) ]]; then
  repo="$hook_cwd"
else
  hook_debug "skip: path outside project ($abs)"
  exit 0
fi

# Record every eligible edit before the optional lint advisory.
if [[ -f "$ledger" ]]; then
  ledger_status=0
  printf '%s' "$input" | python3 "$ledger" record "$repo" >/dev/null 2>&1 || ledger_status=$?
  if ((ledger_status != 0)); then
    hook_debug "ledger record failed (exit $ledger_status) for $repo"
  fi
fi
state="$(bash "$here/opt_in.sh" "$repo" 2>/dev/null)" || {
  hook_debug "skip: opt-in marker .claude/writing-typescript-gate.local is tracked by git; refusing it"
  exit 0
}
if [[ "$state" != enabled ]]; then
  hook_debug "skip: not opted in (marker .claude/writing-typescript-gate.local missing)"
  exit 0
fi
if ! bash "$here/has_ts_config.sh" "$abs"; then
  hook_debug "skip: no package.json with tsconfig.json and an ESLint flat config above $abs"
  exit 0
fi

package_root="$(dirname -- "$abs")"
while [[ ! -f "$package_root/package.json" ]]; do
  parent="$(dirname -- "$package_root")"
  if [[ "$parent" == "$package_root" ]]; then
    hook_debug "skip: no package.json found above $abs"
    exit 0
  fi
  package_root="$parent"
done
resolve_oxlint() {
  if [[ -n "${WRITING_TYPESCRIPT_OXLINT+x}" ]]; then
    if [[ -n "$WRITING_TYPESCRIPT_OXLINT" && -x "$WRITING_TYPESCRIPT_OXLINT" && -f "$WRITING_TYPESCRIPT_OXLINT" ]]; then
      printf '%s' "$WRITING_TYPESCRIPT_OXLINT"
    fi
    return 0
  fi
  if [[ -x "$package_root/node_modules/.bin/oxlint" && -f "$package_root/node_modules/.bin/oxlint" ]]; then
    printf '%s' "$package_root/node_modules/.bin/oxlint"
    return 0
  fi
  local found=""
  if found="$(command -v oxlint 2>/dev/null)"; then
    if [[ "$found" == */mise/shims/oxlint ]]; then
      local mise_bin="${MISE_DATA_DIR:-$HOME/.local/share/mise}/installs/npm-oxlint/latest/node_modules/.bin/oxlint"
      if [[ -x "$mise_bin" && -f "$mise_bin" ]]; then
        printf '%s' "$mise_bin"
      fi
      return 0
    fi
    printf '%s' "$found"
  fi
}

advisories=""

oxlint="$(resolve_oxlint)"
if [[ -n "$oxlint" ]]; then
  ox_args=(
    --threads=1
    --no-error-on-unmatched-pattern
    --react-plugin
    --jsx-a11y-plugin
    --vitest-plugin
    -D correctness
    -D react/rules-of-hooks
    -D react/no-unstable-nested-components
    -D react/no-array-index-key
    -D react/no-deriving-state-in-effects
    -D react/jsx-no-constructed-context-values
    -f unix
  )
  ox_rc=0
  ox_out="$(cd "$package_root" && "$oxlint" "${ox_args[@]}" "$abs" 2>&1)" || ox_rc=$?
  if [[ "$ox_rc" -eq 1 && "$ox_out" != *"mise ERROR"* ]]; then
    hook_debug "ran: oxlint exit=1; recording fast advisory"
    advisories+="writing-typescript oxlint fast advisory (no fixes):"$'\n'"${ox_out%$'\n'}"$'\n'
  else
    hook_debug "skip: oxlint reported no lint findings (exit $ox_rc)"
  fi
else
  hook_debug "skip: oxlint is not installed"
fi

eslint="$package_root/node_modules/.bin/eslint"
if [[ -x "$eslint" && -f "$eslint" ]]; then
  rc=0
  out="$(cd "$package_root" && "$eslint" --no-error-on-unmatched-pattern "$abs" 2>&1)" || rc=$?
  if [[ "$rc" -eq 1 ]]; then
    hook_debug "ran: eslint exit=1; recording advisory"
    advisories+="writing-typescript ESLint advisory (no fixes):"$'\n'"${out%$'\n'}"$'\n'
  else
    hook_debug "skip: eslint reported no lint findings (exit $rc)"
  fi
else
  hook_debug "skip: $eslint is not installed"
fi

if [[ -z "$advisories" ]]; then
  exit 0
fi
python3 - "$advisories" <<'PY'
import json
import sys

context = (
    sys.argv[1].rstrip()
    + "\nHooks never satisfy DONE. Run lint + type-check + scoped tests. "
    "Hook silence is unknown, not green."
)
print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": context}}))
PY
exit 0
