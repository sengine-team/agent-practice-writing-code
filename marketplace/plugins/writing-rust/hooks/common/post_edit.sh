#!/usr/bin/env bash
# post_edit.sh — Claude PostToolUse body for writing-rust.
# Always exits 0 (non-blocking).
# When opt-in: formats the single touched file (the safe autofix), then
# reports clippy + cargo-fmt-check findings for the owning crate as advisory
# — those findings are never auto-fixed. Always tells the agent what it did.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_lib.sh
source "$here/hook_lib.sh" || exit 0
gate="$hook_plugin_root/skills/writing-rust/resolve_gate.sh"

_crate_edition() {
  # Best-effort `edition = "..."` read from a Cargo.toml. Empty when absent
  # or unparsable; the caller omits --edition in that case (rustfmt/cargo's
  # own default applies).
  local manifest="$1/Cargo.toml"
  [[ -f "$manifest" ]] || return 0
  sed -n 's/^edition[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\1/p' "$manifest" | head -n1
}

hook_path_owned() { [[ "$1" == *.rs ]]; }
hook_not_owned="not a .rs file"
hook_post_prepare
abs="$hook_abs"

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
  h0="$(hook_file_hash "$abs")"
  if [[ -n "$edition" ]]; then
    rustfmt_ok=0
    rustfmt --edition "$edition" "$abs" >/dev/null 2>&1 || rustfmt_ok=$?
  else
    rustfmt_ok=0
    rustfmt "$abs" >/dev/null 2>&1 || rustfmt_ok=$?
  fi
  if ((rustfmt_ok != 0)); then
    hook_debug "rustfmt failed (exit $rustfmt_ok) for $abs"
  fi
  h1="$(hook_file_hash "$abs")"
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
