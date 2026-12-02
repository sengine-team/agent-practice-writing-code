#!/usr/bin/env bash
# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/codex_post_edit.sh.tmpl
# Regenerate with: just hooks
# Codex PostToolUse adapter: run the shared body and emit Codex-native output.
# Every adapter failure is advisory and therefore fails open without output.
set -euo pipefail
trap 'exit 0' ERR
if [[ "${WRITING_POSIX_SHELL_HOOK_DEBUG:-}" != "1" ]]; then
  exec 2>/dev/null
fi

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=hook_debug.sh
if [[ -f "$here/hook_debug.sh" ]]; then source "$here/hook_debug.sh"; else hook_debug() { return 0; }; fi
plugin_root="${CLAUDE_PLUGIN_ROOT:-${WRITING_POSIX_SHELL_PLUGIN_ROOT:-$(cd "$here/../.." && pwd)}}"
export CLAUDE_PLUGIN_ROOT="$plugin_root"
export WRITING_POSIX_SHELL_HOOK_HOST=codex
python_bin="${WRITING_POSIX_SHELL_PYTHON:-python3}"
post="${WRITING_POSIX_SHELL_POST_BODY:-$here/post_edit.sh}"
"$python_bin" --version >/dev/null 2>&1
[[ -f "$post" ]]

file_predicate="hooks/common/file_predicate.py"
input_file=""
paths_file=""
deletes_file=""
repos_file=""
unique_repos_file=""
contexts_file=""
payload_file=""
child_file=""
cleanup() {
  [[ -z "$input_file" ]] || rm -f "$input_file"
  [[ -z "$paths_file" ]] || rm -f "$paths_file"
  [[ -z "$deletes_file" ]] || rm -f "$deletes_file"
  [[ -z "$repos_file" ]] || rm -f "$repos_file"
  [[ -z "$unique_repos_file" ]] || rm -f "$unique_repos_file"
  [[ -z "$contexts_file" ]] || rm -f "$contexts_file"
  [[ -z "$payload_file" ]] || rm -f "$payload_file"
  [[ -z "$child_file" ]] || rm -f "$child_file"
}
trap cleanup EXIT
input_file="$(mktemp)"
paths_file="$(mktemp)"
deletes_file="$(mktemp)"
repos_file="$(mktemp)"
unique_repos_file="$(mktemp)"
contexts_file="$(mktemp)"
payload_file="$(mktemp)"
child_file="$(mktemp)"
cat >"$input_file"

"$python_bin" - "$paths_file" "$deletes_file" "$input_file" <<'PY'
import json
import sys
from pathlib import Path

out_path = Path(sys.argv[1])
delete_path = Path(sys.argv[2])
raw = Path(sys.argv[3]).read_text(encoding="utf-8")
paths: list[str] = []
deletes: list[str] = []
seen: set[str] = set()
deleted_or_moved: set[str] = set()
file_predicate = "hooks/common/file_predicate.py"


def normalize(value: str, *, strip: bool = True) -> str:
    path = value.strip() if strip else value
    if len(path) >= 2 and path[0] in {"\"", "'"} and path[-1] == path[0]:
        path = path[1:-1]
    return path


def absolute(value: str) -> str:
    path = value
    if not file_predicate and not path.endswith(".sh"):
        return ""
    try:
        return str(Path(path).absolute() if file_predicate else Path(path).resolve())
    except OSError:
        return path


def header_path(line: str) -> str:
    value = line.split(":", 1)[1]
    # One space separates a patch header from its literal filename.
    return value.removeprefix(" ") if file_predicate else value


def add(value: str) -> None:
    path = value if file_predicate else normalize(value)
    resolved = absolute(path)
    if resolved and resolved not in seen and resolved not in deleted_or_moved:
        seen.add(resolved)
        paths.append(resolved)


def add_delete(value: str) -> None:
    path = value if file_predicate else normalize(value)
    resolved = absolute(path)
    if resolved:
        deleted_or_moved.add(resolved)
        deletes.append(resolved)


try:
    data = json.loads(raw)
except json.JSONDecodeError:
    raise SystemExit(0)
if not isinstance(data, dict):
    raise SystemExit(0)
tool_input = data.get("tool_input")
direct_file_path = ""
scans: list[str] = []
if isinstance(tool_input, dict):
    file_path = tool_input.get("file_path")
    if isinstance(file_path, str):
        direct_file_path = file_path
    for key in ("patch", "input", "command", "diff", "content", "changes"):
        value = tool_input.get(key)
        if isinstance(value, str):
            scans.append(value)
elif isinstance(tool_input, str):
    scans.append(tool_input)
pending: str | None = None
patch_candidates: list[str] = []
for scan in scans:
    for line in scan.splitlines():
        if line.startswith("*** Update File:") or line.startswith("*** Add File:"):
            if pending is not None:
                patch_candidates.append(pending)
            pending = header_path(line)
        elif line.startswith("*** Move to:") and pending is not None:
            add_delete(pending)
            patch_candidates.append(header_path(line))
            pending = None
        elif line.startswith("*** Delete File:"):
            if pending is not None:
                patch_candidates.append(pending)
                pending = None
            add_delete(header_path(line))
if pending is not None:
    patch_candidates.append(pending)
if direct_file_path:
    resolved_direct = absolute(direct_file_path if file_predicate else normalize(direct_file_path, strip=False))
    if resolved_direct and resolved_direct not in deleted_or_moved:
        seen.add(resolved_direct)
        paths.append(resolved_direct)
for candidate in patch_candidates:
    add(candidate)
with out_path.open("wb") as stream:
    for path in paths:
        stream.write(path.encode("utf-8") + b"\0")
with delete_path.open("wb") as stream:
    for path in deletes:
        stream.write(path.encode("utf-8") + b"\0")
PY

if [[ -s "$deletes_file" && -n "$file_predicate" ]]; then
  ledger="${WRITING_POSIX_SHELL_TOUCH_LEDGER:-$here/posix_shell_touch_ledger.py}"
  repo="$(git rev-parse --show-toplevel 2>/dev/null)" || repo="$(pwd -P)"
  while IFS= read -r -d '' removed_path; do
    "$python_bin" - "$input_file" "$removed_path" <<'PYFORGET' |
import json
import sys
from pathlib import Path

event = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
event["tool_input"] = {"file_path": sys.argv[2]}
print(json.dumps(event))
PYFORGET
      "$python_bin" "$ledger" forget "$repo" >/dev/null 2>&1 || true
  done <"$deletes_file"
elif [[ -s "$deletes_file" ]]; then
  ledger="${WRITING_POSIX_SHELL_TOUCH_LEDGER:-$here/posix_shell_touch_ledger.py}"
  hook_cwd="$(pwd -P 2>/dev/null || pwd)"
  git_cmd="${WRITING_POSIX_SHELL_GIT:-git}"
  hook_repo=""
  hook_repo_candidate=""
  if hook_repo_candidate="$("$git_cmd" -C "$hook_cwd" rev-parse --show-toplevel 2>/dev/null)"; then
    hook_repo="$hook_repo_candidate"
  fi
  while IFS= read -r -d '' removed_path; do
    removed_dir="${removed_path%/*}"
    [[ -n "$removed_dir" ]] || removed_dir="/"
    while [[ ! -d "$removed_dir" ]]; do
      parent="${removed_dir%/*}"
      [[ -n "$parent" ]] || parent="/"
      [[ "$parent" != "$removed_dir" ]] || break
      removed_dir="$parent"
    done
    anchor="$(cd "$removed_dir" 2>/dev/null && pwd -P)" || continue
    repo=""
    repo_candidate=""
    if repo_candidate="$("$git_cmd" -C "$removed_dir" rev-parse --show-toplevel 2>/dev/null)"; then
      [[ -n "$hook_repo" && "$repo_candidate" == "$hook_repo" ]] || continue
      repo="$hook_repo"
    fi
    if [[ -z "$repo" ]]; then
      if [[ -z "$hook_repo" && ( "$hook_cwd" == "/" || "$removed_path" == "$hook_cwd" || "$removed_path" == "$hook_cwd/"* ) ]]; then
        repo="$hook_cwd"
      else
        continue
      fi
    fi
    case "$anchor" in "$repo"|"$repo"/*) ;; *) continue ;; esac
    printf '%s\0%s\0' "$repo" "$anchor" >>"$repos_file"
  done <"$deletes_file"
  "$python_bin" - "$repos_file" "$unique_repos_file" <<'PY'
import sys
from pathlib import Path

values = Path(sys.argv[1]).read_bytes().split(b"\0")
pairs = zip(values[0::2], values[1::2], strict=False)
latest: dict[bytes, bytes] = {}
for repo, anchor in pairs:
    if repo and anchor:
        latest[repo] = anchor
with Path(sys.argv[2]).open("wb") as stream:
    for repo, anchor in latest.items():
        stream.write(repo + b"\0" + anchor + b"\0")
PY
  if [[ -f "$ledger" ]]; then
    while IFS= read -r -d '' repo && IFS= read -r -d '' anchor; do
      "$python_bin" - "$input_file" "$anchor" <<'PY' |
import json
import sys
from pathlib import Path

event = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
if not isinstance(event, dict):
    raise SystemExit(1)
event["tool_input"] = {"file_path": sys.argv[2]}
print(json.dumps(event))
PY
        "$python_bin" "$ledger" record "$repo" >/dev/null 2>&1 || true
    done <"$unique_repos_file"
  fi
fi

if [[ ! -s "$paths_file" ]]; then
  hook_debug "skip: adapter found no owned file path in the Codex edit event"
  exit 0
fi
while IFS= read -r -d '' path; do
  "$python_bin" - "$path" "$input_file" >"$payload_file" <<'PY'
import json
import sys
from pathlib import Path

native = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
payload = {"tool_input": {"file_path": sys.argv[1]}}
if isinstance(native, dict):
    session_id = native.get("session_id")
    if isinstance(session_id, str):
        payload["session_id"] = session_id
print(json.dumps(payload))
PY
  bash "$post" <"$payload_file" >"$child_file"
  [[ -s "$child_file" ]] || continue
  "$python_bin" - "$child_file" "$contexts_file" <<'PY'
import json
import sys
from pathlib import Path

try:
    value = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    output = value.get("hookSpecificOutput", {})
    context = output.get("additionalContext", "")
except (AttributeError, json.JSONDecodeError, TypeError):
    raise SystemExit(0)
if isinstance(context, str) and context:
    with Path(sys.argv[2]).open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(context) + "\n")
PY
done <"$paths_file"

if [[ ! -s "$contexts_file" ]]; then
  hook_debug "skip: post-edit body produced no advisory"
  exit 0
fi
"$python_bin" - "$contexts_file" <<'PY'
import json
import sys
from pathlib import Path

parts = [
    json.loads(line)
    for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
]
if parts:
    print(json.dumps({"systemMessage": "\n\n---\n\n".join(parts)}))
PY
exit 0
