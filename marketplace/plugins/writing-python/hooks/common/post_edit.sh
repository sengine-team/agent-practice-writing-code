#!/usr/bin/env bash
# post_edit.sh — Claude PostToolUse body for writing-python.
# Always exits 0 (non-blocking).
# When opt-in: may apply style-only autofix (ruff format + isort via --select I --fix),
# then advisory-lint remaining issues. Always tells the agent what style it applied.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_debug.sh
if [[ -f "$here/hook_debug.sh" ]]; then source "$here/hook_debug.sh"; else hook_debug() { return 0; }; fi
plugin_root="${CLAUDE_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}"
gate="$plugin_root/skills/writing-python/resolve_gate.sh"
ledger="${WRITING_PYTHON_TOUCH_LEDGER:-$here/python_touch_ledger.py}"
pin="${WRITING_PYTHON_RUFF_PIN:-0.14.0}"
git_cmd="${WRITING_PYTHON_GIT:-git}"
hook_cwd="$(pwd -P 2>/dev/null || pwd)"

_file_hash() {
  # portable content hash for change detection
  python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$1"
}

input="$(cat)"
# Empty / invalid JSON → silent no-op (never surface infra as lint).
file_path=""
exec 8< <(
  python3 -c '
import json
import os
import sys

try:
    d = json.load(sys.stdin)
except Exception:
    raise SystemExit(0)
if not isinstance(d, dict):
    raise SystemExit(0)
ti = d.get("tool_input")
if not isinstance(ti, dict):
    raise SystemExit(0)
value = ti.get("file_path")
if not isinstance(value, str) or "\0" in value:
    raise SystemExit(0)
sys.stdout.buffer.write(os.fsencode(value) + b"\0")
' <<<"$input" 2>/dev/null
)
if ! IFS= read -r -d '' file_path <&8; then
  exec 8<&-
  hook_debug "skip: no file_path in hook input"
  exit 0
fi
exec 8<&-

file_path_for_checks="$(
  python3 -c 'import sys; sys.stdout.write(sys.argv[1].strip())' "$file_path" 2>/dev/null
)" || {
  hook_debug "skip: could not read the edited path"
  exit 0
}
if [[ -z "$file_path_for_checks" || "$file_path_for_checks" != *.py ]]; then
  hook_debug "skip: not a .py file ($file_path_for_checks)"
  exit 0
fi
if [[ ! -f "$file_path" ]]; then
  hook_debug "skip: file does not exist ($file_path)"
  exit 0
fi

abs=""
abs_dir=""
exec 9< <(
  python3 - "$file_path" <<'PY' 2>/dev/null
import os
import sys
from pathlib import Path

try:
    resolved = Path(sys.argv[1]).resolve(strict=True)
except (OSError, RuntimeError):
    raise SystemExit(1)
sys.stdout.buffer.write(os.fsencode(resolved) + b"\0")
sys.stdout.buffer.write(os.fsencode(resolved.parent) + b"\0")
PY
)
if ! IFS= read -r -d '' abs <&9; then
  exec 9<&-
  hook_debug "skip: could not resolve $file_path"
  exit 0
fi
if ! IFS= read -r -d '' abs_dir <&9; then
  exec 9<&-
  hook_debug "skip: could not resolve $file_path"
  exit 0
fi
exec 9<&-
repo=""
repo_candidate=""
if repo_candidate="$("$git_cmd" -C "$abs_dir" rev-parse --show-toplevel 2>/dev/null)"; then
  repo="$repo_candidate"
fi
if [[ -z "$repo" ]]; then
  if [[ "$hook_cwd" == "/" || "$abs" == "$hook_cwd" || "$abs" == "$hook_cwd/"* ]]; then
    repo="$hook_cwd"
  else
    # Git identity is unknown and the edit is outside this hook invocation's
    # project. Never let an external edit enable the current repository's Stop.
    hook_debug "skip: path outside project ($abs)"
    exit 0
  fi
fi

# Record before opt-in or Ruff work. Stop is eligible after any real Python edit,
# while ledger failures remain advisory and cannot block PostToolUse.
if [[ -f "$ledger" ]]; then
  printf '%s' "$input" | python3 "$ledger" record "$repo" >/dev/null 2>&1 || true
fi

# opt_in exit 2 (tracked marker) → silent exit 0; never surface infra as lint.
state="$(bash "$here/opt_in.sh" "$repo" 2>/dev/null)" || {
  hook_debug "skip: opt-in marker .claude/writing-python-gate.local is tracked by git; refusing it"
  exit 0
}
if [[ "$state" != "enabled" ]]; then
  hook_debug "skip: not opted in (marker .claude/writing-python-gate.local missing)"
  exit 0
fi

if ! bash "$here/has_ruff_config.sh" "$abs"; then
  hook_debug "skip: no ruff config found above $abs"
  exit 0
fi

# --- Style autofix (format + isort only). Mutates the single file when opt-in.
# Same pin + isolation as --run-file. Does NOT --fix other rule families (e.g. F401).
applied=""
ruff_ok=0
if UV_NO_CONFIG=1 uvx --no-config --isolated "ruff@${pin}" --version >/dev/null 2>&1; then
  ruff_ok=1
  h0="$(_file_hash "$abs")"
  UV_NO_CONFIG=1 uvx --no-config --isolated "ruff@${pin}" format -- "$abs" >/dev/null 2>&1 || true
  h1="$(_file_hash "$abs")"
  UV_NO_CONFIG=1 uvx --no-config --isolated "ruff@${pin}" check --fix --select I --no-cache -- "$abs" >/dev/null 2>&1 || true
  h2="$(_file_hash "$abs")"
  parts=()
  [[ "$h0" != "$h1" ]] && parts+=("ruff format")
  [[ "$h1" != "$h2" ]] && parts+=("ruff check --fix --select I (isort)")
  if ((${#parts[@]} > 0)); then
    applied="$(IFS='; '; echo "${parts[*]}")"
  fi
fi

# --- Remaining diagnostics (read-only). Style already applied above.
rc=0
out=""
if [[ "$ruff_ok" -eq 1 ]]; then
  out="$("$gate" --run-file "$abs" 2>&1)" || rc=$?
else
  # Could not resolve pin → unknown; stay silent (do not invent violations).
  hook_debug "skip: uvx could not run ruff@${pin}"
  exit 0
fi

# Emit when we mutated style and/or there are remaining lint violations.
if [[ -z "$applied" && "$rc" -ne 1 ]]; then
  hook_debug "skip: nothing to report (no style autofix applied, ruff exit $rc)"
  exit 0
fi
hook_debug "ran: ruff@${pin} autofix=${applied:-none} exit=$rc; emitting advisory"

python3 - "$pin" "$abs" "$applied" "$rc" "$out" <<'PY'
import json
import sys

pin, abs_path, applied, rc_s, out = sys.argv[1:6]
rc = int(rc_s)
lines: list[str] = [f"writing-python gate (ruff@{pin}):"]
if applied:
    lines.append(
        f"Applied style autofix to {abs_path} — re-read this file before continuing."
    )
    lines.append(f"  applied: {applied}")
    lines.append(
        "Only format + isort (I) are auto-fixed; other findings stay for you to fix."
    )
if rc == 1 and out.strip():
    lines.append("Remaining diagnostics (advisory, not auto-fixed):")
    lines.append(out.rstrip())
elif applied and rc != 1:
    lines.append("No remaining ruff diagnostics on this file after style autofix.")
lines.append(
    "Hooks never satisfy DONE. Run the project gate "
    "(lint + typecheck + scoped tests). "
    "Hook silence or exit-2 is unknown, not green."
)
print(
    json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": "\n".join(lines),
            }
        }
    )
)
PY
exit 0
