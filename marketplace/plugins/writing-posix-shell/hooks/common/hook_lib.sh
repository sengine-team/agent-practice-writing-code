# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/hook_lib.sh.tmpl
# Regenerate with: just hooks
# shellcheck shell=bash
# hook_lib.sh: sourced steps shared by the writing-posix-shell post-edit, end-of-turn and adapter scripts.
# It sets no shell options. A function that stops a hook calls `exit 0` itself: a skipped
# check is silence. Each command that can fail is tested, so the caller's ERR trap and set -e
# behave as they would inline.

hook_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -f "$hook_dir/hook_debug.sh" ]]; then
  # shellcheck source=hook_debug.sh
  source "$hook_dir/hook_debug.sh"
else
  hook_debug() { return 0; }
fi
hook_plugin_root="${CLAUDE_PLUGIN_ROOT:-$(cd "$hook_dir/../.." && pwd)}"
hook_ledger="${WRITING_POSIX_SHELL_TOUCH_LEDGER:-$hook_dir/posix_shell_touch_ledger.py}"
hook_git="${WRITING_POSIX_SHELL_GIT:-git}"
hook_cwd="$(pwd -P 2>/dev/null || pwd)"
hook_input=""
hook_abs=""
hook_repo=""
hook_line=""
hook_print_out=""
hook_not_owned="not an owned file"

# hook_file_hash FILE: portable content hash for change detection.
hook_file_hash() {
  local out=""
  if command -v sha256sum >/dev/null 2>&1; then
    out="$(sha256sum <"$1")" || return $?
    printf '%s\n' "${out%% *}"
  elif command -v shasum >/dev/null 2>&1; then
    out="$(shasum -a 256 <"$1")" || return $?
    printf '%s\n' "${out%% *}"
  else
    python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$1"
  fi
}

# hook_require_opt_in: stop silently unless hook_repo opted in. A tracked marker is refused.
hook_require_opt_in() {
  local state=""
  state="$(bash "$hook_dir/opt_in.sh" "$hook_repo" 2>/dev/null)" || {
    hook_debug "skip: opt-in marker .claude/writing-posix-shell-gate.local is tracked by git; refusing it"
    exit 0
  }
  if [[ "$state" != "enabled" ]]; then
    hook_debug "skip: not opted in (marker .claude/writing-posix-shell-gate.local missing)"
    exit 0
  fi
}

# hook_find_repo DIR: set hook_repo to the Git root above DIR, else to the project folder when it
# holds the edited file. Exits when the file belongs to neither.
hook_find_repo() {
  local repo_candidate=""
  hook_repo=""
  if repo_candidate="$("$hook_git" -C "$1" rev-parse --show-toplevel 2>/dev/null)"; then
    hook_repo="$repo_candidate"
  fi
  if [[ -z "$hook_repo" ]]; then
    if [[ "$hook_cwd" == "/" || "$hook_abs" == "$hook_cwd" || "$hook_abs" == "$hook_cwd/"* ]]; then
      hook_repo="$hook_cwd"
    else
      # Git identity is unknown and the edit is outside this hook invocation's
      # project. Never let an external edit act on the current repository.
      hook_debug "skip: path outside project ($hook_abs)"
      exit 0
    fi
  fi
}

# hook_record_touch: note the edit in the ledger for the end-of-turn check.
hook_record_touch() {
  if [[ -f "$hook_ledger" ]]; then
    # A ledger failure only skips the later end-of-turn check; it must not stop this hook.
    # Reported through hook_debug only when the record itself fails.
    hook_ledger_status=0
    printf '%s' "$hook_input" | python3 "$hook_ledger" record "$hook_repo" >/dev/null 2>&1 || hook_ledger_status=$?
    if ((hook_ledger_status != 0)); then
      hook_debug "ledger record failed (exit $hook_ledger_status) for $hook_repo"
    fi
  fi
}

# hook_post_prepare: the front half of a PostToolUse body. The caller defines hook_path_owned
# PATH (status 0 for an owned file) and hook_not_owned (the skip reason). Sets hook_input,
# hook_abs and hook_repo, records the edit in the touch ledger, stops unless opted in.
hook_post_prepare() {
  local file_path="" file_path_for_checks="" abs_dir=""
  hook_input="$(cat)"
  # Empty / invalid JSON is a silent no-op (never surface infra as lint).
  exec 8< <(
    python3 -c '
import json
import os
import sys
from pathlib import Path

try:
    d = json.load(sys.stdin)
except Exception:
    raise SystemExit(0)
if not isinstance(d, dict):
    raise SystemExit(0)
ti = d.get("tool_input")
if not isinstance(ti, dict):
    raise SystemExit(0)
value = ti.get("file_path") or ti.get("Path")
if not isinstance(value, str) or "\0" in value:
    raise SystemExit(0)
resolved = parent = ""
if os.path.isfile(value):
    try:
        path = Path(value).resolve(strict=True)
        resolved, parent = str(path), str(path.parent)
    except (OSError, RuntimeError):
        pass
for field in (value, value.strip(), resolved, parent):
    sys.stdout.buffer.write(os.fsencode(field) + b"\0")
' <<<"$hook_input" 2>/dev/null
  )
  if ! IFS= read -r -d '' file_path <&8 ||
    ! IFS= read -r -d '' file_path_for_checks <&8 ||
    ! IFS= read -r -d '' hook_abs <&8 ||
    ! IFS= read -r -d '' abs_dir <&8; then
    exec 8<&-
    hook_debug "skip: no file_path in hook input"
    exit 0
  fi
  exec 8<&-

  if [[ -z "$file_path_for_checks" ]] || ! hook_path_owned "$file_path_for_checks"; then
    hook_debug "skip: $hook_not_owned ($file_path_for_checks)"
    exit 0
  fi
  if [[ ! -f "$file_path" ]]; then
    hook_debug "skip: file does not exist ($file_path)"
    exit 0
  fi

  if [[ -z "$hook_abs" ]]; then
    hook_debug "skip: could not resolve $file_path"
    exit 0
  fi
  hook_find_repo "$abs_dir"
  # Record before opt-in or gate work. Stop is eligible after any real edit,
  # while ledger failures remain advisory and cannot block PostToolUse.
  hook_record_touch
  hook_require_opt_in
}

# hook_stop_prepare: the front half of a Stop body. Sets hook_input and hook_repo. Consumes the
# one-shot edit record first, so unknown ledger state never runs the expensive gate.
hook_stop_prepare() {
  local repo_candidate=""
  hook_input="$(cat)"
  # Stop runs with project cwd; prefer git root.
  hook_repo=""
  if repo_candidate="$("$hook_git" rev-parse --show-toplevel 2>/dev/null)"; then
    hook_repo="$repo_candidate"
  fi
  [[ -z "$hook_repo" ]] && hook_repo="$hook_cwd"
  if [[ ! -d "$hook_repo" ]]; then
    hook_debug "skip: project directory $hook_repo does not exist"
    exit 0
  fi
  if [[ ! -f "$hook_ledger" ]]; then
    hook_debug "skip: touch ledger $hook_ledger is missing"
    exit 0
  fi
  if ! printf '%s' "$hook_input" | python3 "$hook_ledger" consume "$hook_repo" >/dev/null 2>&1; then
    hook_debug "skip: no edit record to consume for this session"
    exit 0
  fi
  hook_require_opt_in
}

# hook_report_unreadable GATE: name a conventions file the resolver cannot read, even without
# debugging. The user has to fix it, and silence would read as "no findings".
hook_report_unreadable() {
  local message=""
  if ! message="$(bash "$1" "$hook_repo" 2>&1 >/dev/null)"; then
    printf '%s\n' "$message" |
      sed -n 's/^resolve_gate\.sh: cannot read /writing-posix-shell hook: &/p' >&2
  fi
}

# hook_stop_resolve GATE LABEL: set hook_print_out to the gate's print and hook_line to its
# first LABEL: line, cleaned. Stops silently when either is missing.
hook_stop_resolve() {
  local gate="$1" label="$2"
  hook_print_out="$(bash "$gate" "$hook_repo" 2>/dev/null)" || {
    hook_report_unreadable "$gate"
    hook_debug "skip: gate resolver could not print the gate for $hook_repo"
    exit 0
  }
  hook_line="$(
    printf '%s\n' "$hook_print_out" | sed -n "s/^${label}:[[:space:]]*//p" | head -n 1
  )"
  hook_line="${hook_line%%#*}" # drop trailing comments from print mode
  hook_line="$(printf '%s' "$hook_line" | sed 's/[[:space:]]*$//')"
  if [[ -z "$hook_line" ]]; then
    hook_debug "skip: resolver printed no ${label}: line"
    exit 0
  fi
}

# hook_stop_emit KIND FIX GATE_TEXT [RUN_PATH]: run hook_line as-is at the repository root and
# print the Stop advisory when it fails, then exit 0. Stop adds no path arguments.
hook_stop_emit() {
  local kind="$1" fix="$2" gate_text="$3" run_path="${4:-$PATH}"
  local rc=0 out="" max=8000
  out="$(
    cd "$hook_repo" && PATH="$run_path" bash -c "$hook_line" 2>&1
  )" || rc=$?

  if [[ "$rc" -eq 0 ]]; then
    hook_debug "skip: ${hook_line} passed (exit 0)"
    exit 0
  fi
  hook_debug "ran: ${hook_line} exited $rc; emitting advisory"

  # Truncate huge floods for the hook payload.
  if ((${#out} > max)); then
    out="${out:0:max}
… (truncated; re-run project ${kind} for full output)"
  fi

  python3 - "$hook_line" "$rc" "$out" "writing-posix-shell" "$kind" "$fix" "$gate_text" <<'PY'
import json
import sys

cmd, rc_s, out, name, kind, fix, gate_text = sys.argv[1:8]
ctx = (
    f"{name} coarse {kind} (advisory Stop):\n"
    f"command: {cmd}\n"
    f"exit: {rc_s}\n"
    f"{out.rstrip()}\n"
    f"Hooks never satisfy DONE. Fix {fix} or re-run the project gate "
    f"({gate_text}). Silence or no-op is unknown, not green."
)
print(
    json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "Stop",
                "additionalContext": ctx,
            }
        }
    )
)
PY
  exit 0
}

# hook_adapter_init HOST BODY_NAME BODY_DEFAULT: for a Codex or Grok adapter that sets
# `trap 'exit 0' ERR`. Silences stderr unless debugging, exports the plugin root and host, sets
# hook_python, hook_mktemp and hook_body (WRITING_POSIX_SHELL_BODY_NAME, else BODY_DEFAULT beside this
# library). Codex also needs a working Python and an existing body.
hook_adapter_init() {
  local host="$1" body_name="$2" body_default="$3" body_var=""
  body_var="WRITING_POSIX_SHELL_${body_name}"
  if [[ "${WRITING_POSIX_SHELL_HOOK_DEBUG:-}" != "1" ]]; then
    exec 2>/dev/null
  fi
  if [[ "$host" == "grok" ]]; then
    hook_plugin_root="${CLAUDE_PLUGIN_ROOT:-${GROK_PLUGIN_ROOT:-${WRITING_POSIX_SHELL_PLUGIN_ROOT:-$(cd "$hook_dir/../.." && pwd)}}}"
  else
    hook_plugin_root="${CLAUDE_PLUGIN_ROOT:-${WRITING_POSIX_SHELL_PLUGIN_ROOT:-$(cd "$hook_dir/../.." && pwd)}}"
  fi
  export CLAUDE_PLUGIN_ROOT="$hook_plugin_root"
  export WRITING_POSIX_SHELL_HOOK_HOST="$host"
  hook_python="${WRITING_POSIX_SHELL_PYTHON:-python3}"
  hook_mktemp=mktemp
  [[ "$host" != "grok" ]] || hook_mktemp="${WRITING_POSIX_SHELL_MKTEMP:-mktemp}"
  hook_body="${!body_var:-$hook_dir/$body_default}"
  if [[ "$host" == "codex" ]]; then
    "$hook_python" --version >/dev/null 2>&1 || return 1
    [[ -f "$hook_body" ]] || return 1
  fi
}

hook_tmp_files=()

# hook_tmp_new NAME...: make a temporary file per NAME and store its path in NAME.
hook_tmp_new() {
  local name path
  for name in "$@"; do
    path="$("$hook_mktemp")" || return 1
    hook_tmp_files+=("$path")
    printf -v "$name" '%s' "$path"
  done
}

# hook_tmp_cleanup: remove those files; use `trap hook_tmp_cleanup EXIT`.
hook_tmp_cleanup() {
  local path
  for path in ${hook_tmp_files[@]+"${hook_tmp_files[@]}"}; do
    # Cleanup runs at exit and must not change the hook's status.
    if ! rm -f "$path" >/dev/null 2>&1; then
      hook_debug "cleanup failed: could not remove $path"
    fi
  done
}
