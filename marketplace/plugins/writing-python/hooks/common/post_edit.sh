#!/usr/bin/env bash
# post_edit.sh — Claude PostToolUse body for writing-python.
# Always exits 0 (non-blocking).
# When opt-in: may apply style-only autofix (ruff format + isort via --select I --fix),
# then advisory-lint remaining issues. Always tells the agent what style it applied.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_lib.sh
source "$here/hook_lib.sh" || exit 0
gate="$hook_plugin_root/skills/writing-python/resolve_gate.sh"
pin="${WRITING_PYTHON_RUFF_PIN:-0.14.0}"

hook_path_owned() { [[ "$1" == *.py ]]; }
hook_not_owned="not a .py file"
hook_post_prepare
abs="$hook_abs"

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
  h0="$(hook_file_hash "$abs")"
  if ! UV_NO_CONFIG=1 uvx --no-config --isolated "ruff@${pin}" format -- "$abs" >/dev/null 2>&1; then
    hook_debug "ruff format failed for $abs"
  fi
  h1="$(hook_file_hash "$abs")"
  if ! UV_NO_CONFIG=1 uvx --no-config --isolated "ruff@${pin}" check --fix --select I --no-cache -- "$abs" >/dev/null 2>&1; then
    hook_debug "ruff check --fix --select I failed for $abs"
  fi
  h2="$(hook_file_hash "$abs")"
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
