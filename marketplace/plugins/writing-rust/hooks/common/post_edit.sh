#!/usr/bin/env bash
# post_edit.sh — Claude PostToolUse body for writing-rust.
# Always exits 0 (non-blocking).
# When opt-in: formats the single touched file (the safe autofix), then
# reports clippy + cargo-fmt-check findings for the owning crate as advisory
# — those findings are never auto-fixed. Always tells the agent what it did.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_debug.sh
if [[ -f "$here/hook_debug.sh" ]]; then source "$here/hook_debug.sh"; else hook_debug() { return 0; }; fi
plugin_root="${CLAUDE_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}"
gate="$plugin_root/skills/writing-rust/resolve_gate.sh"
ledger="${WRITING_RUST_TOUCH_LEDGER:-$here/rust_touch_ledger.py}"
git_cmd="${WRITING_RUST_GIT:-git}"
hook_cwd="$(pwd -P 2>/dev/null || pwd)"

_file_hash() {
  # portable content hash for change detection
  python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$1"
}

_crate_edition() {
  # Best-effort `edition = "..."` read from a Cargo.toml. Empty when absent
  # or unparsable; the caller omits --edition in that case (rustfmt/cargo's
  # own default applies).
  local manifest="$1/Cargo.toml"
  [[ -f "$manifest" ]] || return 0
  sed -n 's/^edition[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" | head -n1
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
if [[ -z "$file_path_for_checks" || "$file_path_for_checks" != *.rs ]]; then
  hook_debug "skip: not a .rs file ($file_path_for_checks)"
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
    # project. Never let an external edit report on the current repository.
    hook_debug "skip: path outside project ($abs)"
    exit 0
  fi
fi

# Record before opt-in or gate work. Stop is eligible after any real Rust
# edit, while ledger failures remain advisory and cannot block PostToolUse.
if [[ -f "$ledger" ]]; then
  printf '%s' "$input" | python3 "$ledger" record "$repo" >/dev/null 2>&1 || true
fi

# opt_in exit 2 (tracked marker) → silent exit 0; never surface infra as lint.
state="$(bash "$here/opt_in.sh" "$repo" 2>/dev/null)" || {
  hook_debug "skip: opt-in marker .claude/writing-rust-gate.local is tracked by git; refusing it"
  exit 0
}
if [[ "$state" != "enabled" ]]; then
  hook_debug "skip: not opted in (marker .claude/writing-rust-gate.local missing)"
  exit 0
fi

# Not part of any cargo project → silent exit 0.
crate_dir="$(bash "$here/has_cargo_config.sh" "$abs")" || {
  hook_debug "skip: no Cargo.toml found above $abs"
  exit 0
}

# --- Format autofix (the ONLY thing that may write to the repository).
# Scoped to exactly the touched file. `cargo fmt -- <file>` was measured to
# also reformat sibling files reachable from the crate's other targets (e.g.
# a lib.rs pulled in via `mod`), so this calls the `rustfmt` binary directly
# on the single absolute path. rustfmt still discovers the crate's
# rustfmt.toml by walking up from that path, so project style is honored.
applied=""
rust_ok=0
if command -v cargo >/dev/null 2>&1 && command -v rustfmt >/dev/null 2>&1; then
  rust_ok=1
  edition="$(_crate_edition "$crate_dir")"
  h0="$(_file_hash "$abs")"
  if [[ -n "$edition" ]]; then
    rustfmt --edition "$edition" "$abs" >/dev/null 2>&1 || true
  else
    rustfmt "$abs" >/dev/null 2>&1 || true
  fi
  h1="$(_file_hash "$abs")"
  if [[ "$h0" != "$h1" ]]; then
    applied="rustfmt (cargo fmt's formatter, scoped to this file only)"
  fi
fi

# --- Remaining diagnostics (read-only, crate-scoped): cargo fmt --check +
# clippy at the project's resolved gate level. Never auto-fixed.
rc=0
out=""
if [[ "$rust_ok" -eq 1 ]]; then
  out="$("$gate" --run "$crate_dir" 2>&1)" || rc=$?
else
  # Could not resolve cargo/rustfmt → unknown; stay silent (do not invent
  # violations, and do not claim a format that did not run).
  hook_debug "skip: cargo or rustfmt is not available"
  exit 0
fi

# Emit when we mutated the file's formatting and/or the gate found a
# violation. rc == 2 (gate could not run) is not a violation and is not
# silence-worthy on its own when we already applied formatting: say so
# honestly rather than staying quiet or claiming a clean advisory pass.
if [[ -z "$applied" && "$rc" -ne 1 ]]; then
  hook_debug "skip: nothing to report (no format applied, gate exit $rc)"
  exit 0
fi
hook_debug "ran: rustfmt applied=${applied:-none} gate exit=$rc; emitting advisory"

python3 - "$abs" "$applied" "$rc" "$out" <<'PY'
import json
import sys

abs_path, applied, rc_s, out = sys.argv[1:5]
rc = int(rc_s)
lines: list[str] = ["writing-rust gate (cargo fmt + clippy pedantic):"]
if applied:
    lines.append(
        f"Applied format autofix to {abs_path} — re-read this file before continuing."
    )
    lines.append(f"  applied: {applied}")
    lines.append(
        "Only formatting is auto-fixed; clippy findings stay for you to fix."
    )
if rc == 1 and out.strip():
    lines.append("Remaining diagnostics (advisory, not auto-fixed):")
    lines.append(out.rstrip())
elif rc == 0 and applied:
    lines.append("No remaining diagnostics from the writing-rust gate after formatting.")
elif rc == 2:
    lines.append(
        "writing-rust gate could not run the advisory fmt/clippy pass on this crate."
    )
lines.append(
    "Hooks never satisfy DONE. Run the project gate "
    "(cargo fmt --check + clippy pedantic + scoped cargo test). "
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
