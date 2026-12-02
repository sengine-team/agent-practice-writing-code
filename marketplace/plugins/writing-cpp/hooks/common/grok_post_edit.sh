#!/usr/bin/env bash
# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/grok_post_edit.sh.tmpl
# Regenerate with: just hooks
# grok_post_edit.sh — Grok PostToolUse adapter → shared post_edit.sh
#
# The global ~/.grok/hooks/ gate is the installed route today (always trusted),
# installed via hooks/grok/install_grok_hooks.sh. It is also the only route that
# works: Grok 1.0.5 finds a plugin's hooks/hooks.json, lists it in `grok inspect`
# as hookType "file", and never loads a handler out of it. Confirmed 2026-08-26
# by firing test, with a control hook in ~/.grok/hooks/ firing on the same runs.
# Do not move this gate into the plugin without repeating that test on a newer
# Grok.
#
# Stdin is camelCase (toolName, toolInput) with native tools write|search_replace.
# PostToolUse is passive on Grok: stdout is ignored for model injection; on-disk
# format autofix from post_edit still applies. We still emit Claude-shaped JSON
# for scrollback / tests / future host support.
set -euo pipefail
trap 'exit 0' ERR
if [[ "${WRITING_CPP_HOOK_DEBUG:-}" != "1" ]]; then
  exec 2>/dev/null
fi

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_debug.sh
if [[ -f "$here/hook_debug.sh" ]]; then source "$here/hook_debug.sh"; else hook_debug() { return 0; }; fi
plugin_root="${CLAUDE_PLUGIN_ROOT:-${GROK_PLUGIN_ROOT:-${WRITING_CPP_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}}}"
export CLAUDE_PLUGIN_ROOT="$plugin_root"
export WRITING_CPP_HOOK_HOST=grok
post="${WRITING_CPP_POST_BODY:-$here/post_edit.sh}"
mktemp_cmd="${WRITING_CPP_MKTEMP:-mktemp}"

input_file=""
child_file=""
cleanup() {
  [[ -z "$input_file" ]] || rm -f "$input_file" >/dev/null 2>&1 || true
  [[ -z "$child_file" ]] || rm -f "$child_file" >/dev/null 2>&1 || true
}
trap cleanup EXIT
input_file="$("$mktemp_cmd")"
child_file="$("$mktemp_cmd")"
cat >"$input_file"

payload="$(
  python3 - "$input_file" <<'PY'
import json
import sys
from pathlib import Path

raw = Path(sys.argv[1]).read_text(encoding="utf-8")
try:
    data = json.loads(raw)
except json.JSONDecodeError:
    raise SystemExit(0)


def pick(obj: object, *keys: str) -> object:
    if not isinstance(obj, dict):
        return None
    for key in keys:
        if key in obj and obj[key] is not None:
            return obj[key]
    return None


tool_input = pick(data, "toolInput", "tool_input")
if not isinstance(tool_input, dict):
    tool_input = {}

path = pick(
    tool_input,
    "file_path",
    "filePath",
    "path",
    "target_file",
    "targetFile",
)
if not isinstance(path, str):
    raise SystemExit(0)
file_predicate = ""
path_for_checks = path if file_predicate else path.strip()
if not path_for_checks or (not file_predicate and not path_for_checks.endswith((".cpp", ".cc", ".cxx", ".c++", ".hpp", ".hh", ".hxx", ".h", ".ipp", ".tpp", ".cppm", ".ixx"))):
    raise SystemExit(0)

try:
    abs_path = str(Path(path).absolute() if file_predicate else Path(path).expanduser().resolve())
except OSError:
    abs_path = path

payload = {"tool_input": {"file_path": abs_path}}
session_id = pick(data, "sessionId", "session_id")
if isinstance(session_id, str):
    payload["sessionId"] = session_id
print(json.dumps(payload))
PY
)" || exit 0

if [[ -z "${payload:-}" ]]; then
  hook_debug "skip: adapter found no owned file path in the Grok edit event"
  exit 0
fi
if ! printf '%s' "$payload" | bash "$post" >"$child_file"; then
  hook_debug "skip: post-edit body exited nonzero; failing open"
  exit 0
fi
cat "$child_file"
exit 0
