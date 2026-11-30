#!/usr/bin/env bash
# resolve_gate.sh — print the writing-rust dev gate for a project dir, or run a
# READ-ONLY verification.
#
#   resolve_gate.sh <dir>        print the resolved gate (stable contract output)
#   resolve_gate.sh --run <dir>  read-only verify: cargo fmt --check + clippy pedantic
#                                exit 0 clean · 1 violation · 2 could not run
#
# FLAG ORDER: -W clippy::pedantic is written before -D warnings as a house
# convention so every printed command matches. It is not a correctness rule.
# Measured on clippy 0.1.98, both orders exit 101 on a pedantic-only violation,
# because -D warnings promotes whatever is at warn level after all flags are
# processed. Repeating the same lint or group IS order-sensitive: last wins.
#
# LADDER (first match wins), print mode. gate_discovery.py walks rungs 1-6 and the script search; this script owns
# rungs 7-8, which are the generic defaults. --run is a uniform host-agnostic backstop and
# never shells out to a project runner.
#   1. [gate] in rust-conventions.toml (root or a parent, up to the git root): explicit wins.
#   2. Makefile with lint and test targets (fmt optional), or a justfile with lint and test
#      recipes `just` can run with no arguments. The Makefile stays ahead of the justfile so
#      adding a justfile never changes how a repo already resolves.
#   3. mise tasks (mise.toml, .mise.toml, mise/config.toml, mise-tasks/, .mise/tasks/).
#   4. Taskfile.yml (go-task).
#   5. cargo aliases in .cargo/config.toml (`lint` needed; `cargo test` is built in).
#   6. an xtask crate whose sources name lint and test.
#   A runner counts only when its executable is on PATH; otherwise print mode adds a `note:`
#   line and moves on. After the runners: scripts named like check/lint/test under scripts/,
#   bin/ or tools/ (used only when unambiguous), with CI steps and README commands reported as
#   `candidate:` lines and never run. When scripts exist but none is clearly the gate, no
#   commands print and an `ask:` line tells the agent to ask the owner.
#   7. Cargo.toml carries a [lints.clippy] table -> the table supplies the lint
#      levels; the command drops -W clippy::pedantic and keeps only -D warnings, so
#      config-as-spec governs instead of the hardcoded flag. Both modes detect this rung with
#      the same real TOML parse (see _pedantic_group_status below), so a table written only as
#      `[lints.clippy.pedantic]`, with no separate `[lints.clippy]` header, still trips this rung
#      in print mode exactly as it already did in --run. Print mode falls back to a substring
#      grep for the literal `[lints.clippy]` header only when python3/tomllib is unavailable
#      to do that parse at all.
#   8. Else raw cargo with the pedantic flags this script supplies.
#   Rungs 7 and 8 print `note: no project gate found; using defaults`.
#
# TWO SUPPRESSION SURFACES, TWO CHECKS (--run only). SKILL.md section 4 rule 1 forbids a
# crate-wide, unreasoned suppression of the whole pedantic group. That suppression can be
# written in two independent places, and neither check sees the other's:
#   * the MANIFEST -- `[lints.clippy] pedantic = "allow"` and its spellings. Caught by a real
#     TOML parse (_pedantic_group_status) and overridden by re-forcing -W clippy::pedantic on
#     the command line, which wins because cargo turns the manifest table into flags that the
#     appended flag then outranks.
#   * the SOURCE -- `#![allow(clippy::pedantic)]` and its spellings. A source attribute beats a
#     command-line -W, so re-forcing cannot override it; it is reported as a violation instead.
#     Caught by _source_group_status below, which asks rustc itself rather than matching text.
# The two are disjoint by construction: a manifest-level allow produces no source attribute and
# so no forbidden_lint_groups diagnostic, and a source attribute is invisible to the TOML parse.
set -euo pipefail

mode="print"
if [ "${1:-}" = "--run" ]; then
  mode="run"
  shift
fi

dir="${1:-}"
if [ -z "$dir" ]; then
  echo "usage: resolve_gate.sh [--run] <dir>" >&2
  exit 2
fi
if [ ! -d "$dir" ]; then
  echo "resolve_gate.sh: no such directory: $dir" >&2
  exit 2
fi

# Rung 2 detection: a [lints.clippy] table declared directly in this Cargo.toml.
# Deliberately narrow (the exact table, not [workspace.lints.clippy] or a
# nested/inherited table) so a project that has genuinely adopted strict-lints.toml
# is recognized, without guessing at workspace inheritance this script cannot resolve
# without invoking cargo metadata.
#
# Shares _pedantic_group_status's real TOML parse (defined below) instead of grepping for
# the literal `[lints.clippy]` header line, so print mode and --run agree on which manifests
# carry the table: a manifest whose only lints declaration is `[lints.clippy.pedantic]`, with
# no separate `[lints.clippy]` header, still resolves to the same `lints.clippy` table
# structurally and so still trips rung 2 in print mode, exactly as it already did in --run.
# Only when python3/tomllib is unavailable to do that parse does this fall back to the old
# substring check, so print mode still degrades to a best-effort answer instead of requiring
# python3 outright.
_has_lints_clippy_table() {
  local dir="$1"
  local manifest="$dir/Cargo.toml"
  [ -f "$manifest" ] || return 1
  local status
  status="$(_pedantic_group_status "$dir")" || true
  case "$status" in
    no-table)
      return 1
      ;;
    parse-unavailable)
      grep -qE '^\[lints\.clippy\]' "$manifest"
      ;;
    *)
      return 0
      ;;
  esac
}

# --run only: classify this manifest's lints.clippy table for the pedantic-group override.
# This is a real TOML parse (Python's stdlib tomllib), not a text match or a header-line grep,
# so it does not depend on the table announcing itself with a literal `[lints.clippy]` header
# line: `[lints.clippy.pedantic]` on its own implies the same `lints.clippy` table structurally,
# and tomllib resolves that the same way cargo's own manifest parser does. Every spelling of the
# same structure -- inline table (`pedantic = { level = "allow" }`), sub-table
# (`[lints.clippy.pedantic]` + `level = "allow"`), bare-string shorthand (`pedantic = "allow"`),
# or a quoted key anywhere in the path (`[lints."clippy".pedantic]`) -- normalizes to the same
# parsed value and is caught alike. It is immune to comments and string contents by
# construction, not by a special case for either: a TOML parser does not see a comment or the
# text inside a string as lint data in the first place.
#
# The override this feeds (SKILL.md section 4 rule 1: no crate-wide, unreasoned pedantic
# suppression) only ever targets the table's own `pedantic` key set to level "allow". A table
# that omits pedantic entirely, or sets it to warn/deny and narrows individual lints underneath
# (the shipped strict-lints.toml's `must-use-candidate = allow` is exactly this), keeps
# governing --run same as it always has -- config-as-spec, honored.
#
# Prints exactly one of four tokens on stdout and always exits 0 (the caller decides what to do
# with the token; a parse failure is never signalled via a nonzero exit here so it is not
# mistaken for a shell error):
#   no-table            no lints.clippy table at all (any spelling) -- rung 3, force pedantic.
#   group-allowed       the table sets clippy.pedantic to level "allow", however spelled.
#   not-group-allowed   the table exists and does not set pedantic to allow (no pedantic key,
#                        pedantic at warn/deny, or a malformed lints/lints.clippy shape).
#   parse-unavailable   no python3 on PATH, no tomllib (needs Python 3.11+), or the manifest
#                        did not parse as TOML at all. The caller MUST treat this as "could not
#                        run" (exit 2), never default it to no-table or not-group-allowed
#                        (either could let a real crate-wide suppression through unnoticed) nor
#                        to group-allowed (forcing `-W clippy::pedantic` back onto the command
#                        line over a manifest this script never actually read would, per the
#                        FLAG ORDER note above, re-mention every member lint and so silence that
#                        table's own legitimate narrow allows too -- e.g. the shipped
#                        strict-lints.toml's `must-use-candidate = allow` -- turning a clean,
#                        policy-compliant crate into a false failure). No guess here is safe, so
#                        the script does not guess.
_pedantic_group_status() {
  local manifest="$1/Cargo.toml"
  # Fast path, not a security check: a manifest that never mentions the substring "lints"
  # anywhere cannot declare a lints table under any TOML spelling this script needs to
  # handle -- a table header, a dotted key, and a quoted key all still contain that literal
  # substring. Skipping the parser here means a project with no lints table at all never
  # needs python3 to use --run; only a manifest that could plausibly carry one does.
  if ! grep -q 'lints' "$manifest" 2>/dev/null; then
    echo "no-table"
    return 0
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    echo "parse-unavailable"
    return 0
  fi
  python3 - "$manifest" <<'PY'
import sys

try:
    import tomllib
except ImportError:
    print("parse-unavailable")
    raise SystemExit(0)

path = sys.argv[1]
try:
    with open(path, "rb") as handle:
        manifest = tomllib.load(handle)
except (OSError, tomllib.TOMLDecodeError):
    print("parse-unavailable")
    raise SystemExit(0)


def level_is_allow(value: object) -> bool:
    if isinstance(value, str):
        return value == "allow"
    if isinstance(value, dict):
        return value.get("level") == "allow"
    return False


try:
    lints = manifest.get("lints")
    clippy = lints.get("clippy") if isinstance(lints, dict) else None
    if clippy is None:
        print("no-table")
    elif not isinstance(clippy, dict):
        # `lints.clippy` present but not a table -- not a shape cargo itself accepts either;
        # treat as unreadable rather than guess which branch it meant.
        print("parse-unavailable")
    else:
        pedantic = clippy.get("pedantic")
        print("group-allowed" if level_is_allow(pedantic) else "not-group-allowed")
except Exception:
    # Structurally valid TOML that is not shaped like a Cargo manifest (e.g. `lints` present
    # as something other than a table) -- treat as unreadable rather than guess.
    print("parse-unavailable")
PY
}

# --run only: does this crate's SOURCE allow the whole pedantic group away?
#
# WHY THIS IS NOT A TEXT MATCH. The manifest check above escaped pattern-matching by handing
# the manifest to a real TOML parser. The source-level equivalent would be hand-rolling a Rust
# lexer -- it would have to survive line comments, block comments (nested ones included), string
# and raw-string literals holding the attribute text, whitespace and newlines inside the
# attribute, `#![allow(clippy::pedantic, clippy::nursery)]` lists, `cfg_attr`, raw identifiers,
# and macro-expanded attributes. Instead this asks the only parser that is already authoritative
# here: rustc.
#
# THE MECHANISM. `forbid` is the one lint level a source attribute may not override. Running
# clippy with the group forbidden makes rustc's own lint-level machinery report every attribute
# that tries to lower it, as the built-in `forbidden_lint_groups` future-incompatibility
# diagnostic, and that diagnostic names the exact level and lint the attribute asked for --
# `allow(clippy::pedantic)` versus `allow(clippy::cast_lossless)`. Reading it back out of
# `--message-format=json` therefore distinguishes the two cases this skill deliberately treats
# differently, which no amount of forcing on the command line can do:
#   * the group suppression rule 1 forbids -> `allow(clippy::pedantic)` (or `expect(...)`, or
#     the strictly broader `allow(warnings)`, which silences pedantic along with everything
#     else). Reported, exit 1.
#   * a narrow per-lint allow -> `allow(clippy::cast_lossless)`. Config-as-spec, and
#     indistinguishable from a reasoned one, so it is left alone exactly as before. This is why
#     `--force-warn clippy::pedantic` was rejected as the mechanism: it does beat a source-level
#     attribute, but it beats every narrow per-lint allow with it, silently, with nothing in its
#     output to tell the two apart.
# `warn(clippy::pedantic)` and `deny(clippy::pedantic)` in source are not suppressions and are
# not matched -- the level is read from the diagnostic, not assumed.
#
# The probe is a second, separate clippy invocation. It cannot be folded into the real one:
# forbidding the group is exactly what turns every legitimate narrow allow into an error, so its
# exit status is meaningless and is deliberately ignored. Only the diagnostics are read.
#
# Prints a token on the first line and, for a violation, one indented `file:line:col
# level(lint)` detail line per distinct site after it. Always exits 0; the caller decides what a
# token means.
#   source-clean         the probe ran and found no group-level allow.
#   source-group-allowed the probe found at least one; detail lines follow.
#   probe-unavailable    no python3 on PATH to read the JSON, and the fast path below could not
#                         rule the question out. Caller MUST treat as "could not run" (exit 2).
#   probe-incomplete     cargo produced no build-finished event, so the probe never ran to
#                         completion (a broken manifest, a cargo that is not cargo). Same: the
#                         caller MUST exit 2. Neither token may be defaulted to source-clean;
#                         that would pass a crate this script never actually read.
_source_group_status() {
  local dir="$1"
  # Fast path, and the same kind of claim as the manifest one above: an attribute naming
  # `clippy::pedantic` or `warnings` cannot be written without the literal substring `pedantic`
  # or `warnings` appearing in some .rs file of the crate. When none does, there is nothing for
  # the probe to find, so a project with no source-level suppression keeps --run at one clippy
  # invocation and keeps python3 optional, exactly as the `grep -q lints` fast path does for
  # manifests. What this cannot see -- and neither can the manifest fast path -- is code
  # generated into OUT_DIR and `include!`d, or an attribute injected by a macro defined in a
  # dependency. Anything grep itself could not answer (a status other than 0 or 1) probes
  # anyway rather than assuming the crate is clean.
  local rc=0
  grep -rqE --include='*.rs' --exclude-dir=target 'pedantic|warnings' "$dir" >/dev/null 2>&1 \
    || rc=$?
  if [ "$rc" = 1 ]; then
    echo "source-clean"
    return 0
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    echo "probe-unavailable"
    return 0
  fi
  local events
  events="$(cargo clippy --manifest-path "$dir/Cargo.toml" --all-targets --all-features \
    --message-format=json -- -F clippy::pedantic -F warnings 2>/dev/null)" || true
  printf '%s\n' "$events" | python3 -c "$(_source_probe_py)"
}

_source_probe_py() {
  cat <<'PY'
import json
import sys

# The exact `level(lint)` heads that mean "the whole pedantic group was allowed away".
# `warnings` is listed because it is the strictly broader hammer: it silences pedantic together
# with every other warn-level lint, so treating it as anything but the same violation would
# leave a one-word bypass of this check sitting in plain sight.
BLANKET = frozenset(
    f"{level}({lint})"
    for level in ("allow", "expect")
    for lint in ("clippy::pedantic", "warnings")
)

found = set()
finished = False

for line in sys.stdin:
    line = line.strip()
    if not line.startswith("{"):
        continue
    try:
        event = json.loads(line)
    except ValueError:
        continue
    reason = event.get("reason")
    if reason == "build-finished":
        finished = True
        continue
    if reason != "compiler-message":
        continue
    message = event.get("message")
    if not isinstance(message, dict):
        continue
    code = message.get("code")
    if not isinstance(code, dict) or code.get("code") != "forbidden_lint_groups":
        continue
    text = message.get("message")
    if not isinstance(text, str):
        continue
    # "allow(clippy::pedantic) incompatible with previous forbid" -> "allow(clippy::pedantic)".
    head = text.split(" ", 1)[0]
    if head not in BLANKET:
        continue
    where = "<unknown>"
    spans = message.get("spans")
    if isinstance(spans, list):
        for span in spans:
            if isinstance(span, dict) and span.get("is_primary"):
                where = "{}:{}:{}".format(
                    span.get("file_name"), span.get("line_start"), span.get("column_start")
                )
                break
    found.add(f"  {where}  {head}")

if not finished:
    print("probe-incomplete")
elif found:
    print("source-group-allowed")
    for entry in sorted(found):
        print(entry)
else:
    print("source-clean")
PY
}

if [ "$mode" = "print" ]; then
  # gate_discovery.py (shared with writing-python and writing-typescript) walks the ladder
  # described at the top of this file and prints what it found. When it finds nothing this
  # script prints the generic cargo defaults and says so.
  # Builtins only: --run mode tests strip external tools such as dirname from PATH.
  script_path="${BASH_SOURCE[0]}"
  case "$script_path" in */*) script_dir="$(cd "${script_path%/*}" && pwd)" ;; *) script_dir="$(pwd)" ;; esac
  discovery=''
  discovery_rc=0
  helper="$script_dir/gate_discovery.py"
  if [ -f "$helper" ] && command -v python3 >/dev/null 2>&1; then
    discovery="$(python3 -I "$helper" --lang rust --style plain --root "$(cd "$dir" && pwd)" 2>&1)" || discovery_rc=$?
  else
    discovery_rc=127
  fi
  if [ "$discovery_rc" -eq 2 ]; then
    echo "resolve_gate.sh: $discovery" >&2
    exit 2
  fi
  discovery_source=''
  if [ "$discovery_rc" -eq 0 ]; then
    discovery_source="$(printf '%s\n' "$discovery" | sed -n 's/^source:[[:space:]]*//p' | head -n 1)"
  fi
  if [ -n "$discovery_source" ] && [ "$discovery_source" != none ]; then
    printf '%s\n' "$discovery"
    exit 0
  fi
  if [ "$discovery_rc" -eq 0 ] && printf '%s\n' "$discovery" | grep -q '^ask:'; then
    printf '%s\n' "$discovery"
    exit 0
  fi

  if _has_lints_clippy_table "$dir"; then
    echo "source: cargo-lints-table"
    echo "fmt: cargo fmt --check"
    echo "lint: cargo clippy --all-targets --all-features -- -D warnings"
    echo "test: cargo test"
  else
    echo "source: cargo"
    echo "fmt: cargo fmt --check"
    echo "lint: cargo clippy --all-targets --all-features -- -W clippy::pedantic -D warnings"
    echo "test: cargo test"
  fi
  if [ "$discovery_rc" -eq 0 ]; then
    printf '%s\n' "$discovery" | grep '^note:' || true
  else
    echo "note: gate discovery could not run (python3 3.11+ and gate_discovery.py are needed)"
  fi
  echo "note: no project gate found; using defaults"
  if [ "$discovery_rc" -eq 0 ]; then
    printf '%s\n' "$discovery" | grep '^candidate:' || true
  fi
  exit 0
fi

if ! command -v cargo >/dev/null 2>&1; then
  echo "resolve_gate.sh: no cargo on PATH" >&2
  exit 2
fi
if [ ! -f "$dir/Cargo.toml" ]; then
  echo "resolve_gate.sh: no Cargo.toml in: $dir" >&2
  exit 2
fi

status=0
cargo fmt --check --manifest-path "$dir/Cargo.toml" || status=1
# The `|| true` matters under `set -e`: a plain assignment statement propagates a failed
# command substitution's exit status and would abort the script right here, before the case
# statement below ever runs -- skipping the "could not run" message entirely and exiting with
# whatever stray status the failure happened to carry. An empty pedantic_status still falls
# through to the parse-unavailable case below either way, however the underlying command failed.
pedantic_status="$(_pedantic_group_status "$dir")" || true
case "$pedantic_status" in
  not-group-allowed)
    cargo clippy --manifest-path "$dir/Cargo.toml" --all-targets --all-features -- \
      -D warnings || status=1
    ;;
  no-table | group-allowed)
    # No table, or a table that allows the pedantic group away: force pedantic back on.
    # The appended -W clippy::pedantic -D warnings comes after anything cargo derives from the
    # table on the clippy command line, and the last mention of a lint or group wins (see the
    # FLAG ORDER note at the top of this file) -- so this overrides a crate-wide `pedantic =
    # { level = "allow" }` even though the table is otherwise honored.
    cargo clippy --manifest-path "$dir/Cargo.toml" --all-targets --all-features -- \
      -W clippy::pedantic -D warnings || status=1
    ;;
  *)
    # parse-unavailable: this script cannot verify whether the manifest's lints.clippy table
    # (if any) allows the pedantic group away -- see _pedantic_group_status. Refuse to guess in
    # either direction; neither honoring nor overriding a table is safe here.
    echo "resolve_gate.sh: cannot verify $dir/Cargo.toml's lints table (need python3 with" \
      "tomllib, Python 3.11+)" >&2
    exit 2
    ;;
esac

# The manifest override above cannot reach a source-level `#![allow(clippy::pedantic)]`: a
# source attribute outranks the `-W clippy::pedantic` it appends. So the source surface gets its
# own check, and a group allow found there is reported as the violation it is rather than
# overridden. `|| true` for the same reason as the assignment above: under `set -e` a failed
# command substitution in a bare assignment would abort before the case statement runs.
source_status="$(_source_group_status "$dir")" || true
# Split token from detail lines with parameter expansion rather than `| head -n 1`: under
# `set -o pipefail` a reader that exits before the writer finishes turns SIGPIPE into a failed
# pipeline, and a bare assignment from a failed pipeline aborts the script under `set -e`.
source_token="${source_status%%$'\n'*}"
case "$source_token" in
  source-clean)
    ;;
  source-group-allowed)
    echo "resolve_gate.sh: source-level suppression of the whole pedantic group" \
      "(SKILL.md section 4 rule 1). A source attribute outranks -W clippy::pedantic, so this" \
      "cannot be overridden -- remove it or narrow it to the individual lints:" >&2
    printf '%s\n' "${source_status#*$'\n'}" >&2
    status=1
    ;;
  probe-unavailable)
    echo "resolve_gate.sh: cannot verify whether $dir's source allows the pedantic group away" \
      "(need python3 to read cargo's JSON diagnostics)" >&2
    exit 2
    ;;
  *)
    # probe-incomplete, or no token at all: cargo never finished the probe run.
    echo "resolve_gate.sh: the source-level pedantic-group probe did not complete for $dir" \
      "(cargo produced no build-finished event)" >&2
    exit 2
    ;;
esac
exit "$status"
