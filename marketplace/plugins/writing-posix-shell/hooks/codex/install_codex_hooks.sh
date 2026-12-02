#!/usr/bin/env bash
# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/install_codex_hooks.sh.tmpl
# Regenerate with: just hooks
# install_codex_hooks.sh — install the Codex agents and remove the legacy hook block
#
#   install_codex_hooks.sh [--plugin-root PATH] [--config PATH]
#                          [--agents-dir PATH] [--rollback] [--uninstall]
#
# Normal mode copies the plugin's agents/*.toml into the agents directory
# (default: agents/ beside the config, ${CODEX_HOME:-$HOME/.codex}/agents)
# and removes the legacy config block. --uninstall removes both. Neither
# replaces nor deletes an agent file you edited. --rollback restores the
# legacy block and leaves the agents alone. New plugin-native hooks must be
# trusted in the Codex TUI (/hooks).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
plugin_root="$(cd "$here/../.." && pwd)"
config="${CODEX_HOME:-$HOME/.codex}/config.toml"
agents_dir=""
rollback=0
uninstall=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --plugin-root)
      [[ $# -ge 2 && "$2" != -* ]] || {
        echo "missing value for --plugin-root" >&2
        exit 2
      }
      plugin_root="$(cd "$2" && pwd)"
      shift 2
      ;;
    --config)
      [[ $# -ge 2 && "$2" != -* ]] || {
        echo "missing value for --config" >&2
        exit 2
      }
      config="$2"
      shift 2
      ;;
    --agents-dir)
      [[ $# -ge 2 && "$2" != -* ]] || {
        echo "missing value for --agents-dir" >&2
        exit 2
      }
      agents_dir="$2"
      shift 2
      ;;
    --rollback)
      [[ "$uninstall" -eq 0 ]] || {
        echo "--rollback and --uninstall cannot be combined" >&2
        exit 2
      }
      rollback=1
      shift
      ;;
    --uninstall)
      [[ "$rollback" -eq 0 ]] || {
        echo "--rollback and --uninstall cannot be combined" >&2
        exit 2
      }
      uninstall=1
      shift
      ;;
    -h|--help)
      sed -n '5,15p' "$0"
      exit 0
      ;;
    *)
      echo "unknown arg: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$agents_dir" ]]; then
  agents_dir="$(dirname -- "$config")/agents"
fi

template="$here/managed_block.toml"
[[ -f "$template" ]] || { echo "missing $template" >&2; exit 1; }

export WPS_PLUGIN_ROOT="$plugin_root"
export WPS_CONFIG="$config"
export WPS_ROLLBACK="$rollback"
export WPS_TEMPLATE="$template"

python3 <<'PY'
from __future__ import annotations

import json
import os
import shlex
import stat
import tempfile
import tomllib
from pathlib import Path

BEGIN = "# writing-posix-shell gate begin"
END = "# writing-posix-shell gate end"


def _scan_line(line: str, state: str | None) -> str | None:
    i = 0
    while i < len(line):
        if state == "multiline-literal":
            quote_at = line.find("'", i)
            if quote_at == -1:
                return state
            run_end = quote_at
            while run_end < len(line) and line[run_end] == "'":
                run_end += 1
            run_length = run_end - quote_at
            if run_length >= 3:
                if run_length > 5:
                    raise ValueError("ambiguous TOML multiline literal string")
                state = None
            i = run_end
            continue
        if state == "multiline-basic":
            quote_at = line.find('"', i)
            if quote_at == -1:
                return state
            run_end = quote_at
            while run_end < len(line) and line[run_end] == '"':
                run_end += 1
            backslashes = 0
            before = quote_at - 1
            while before >= 0 and line[before] == "\\":
                backslashes += 1
                before -= 1
            closable_quotes = run_end - quote_at - (backslashes % 2)
            if closable_quotes >= 3:
                if closable_quotes > 5:
                    raise ValueError("ambiguous TOML multiline basic string")
                state = None
            i = run_end
            continue

        char = line[i]
        if char == "#":
            return state
        if line.startswith("'''", i):
            state = "multiline-literal"
            i += 3
            continue
        if line.startswith('\"\"\"', i):
            state = "multiline-basic"
            i += 3
            continue
        if char == "'":
            closing = line.find("'", i + 1)
            if closing == -1:
                raise ValueError("unterminated TOML literal string")
            i = closing + 1
            continue
        if char == '"':
            i += 1
            while i < len(line):
                if line[i] == "\\":
                    i += 2
                elif i < len(line) and line[i] == '"':
                    i += 1
                    break
                else:
                    i += 1
            else:
                raise ValueError("unterminated TOML basic string")
            continue
        i += 1
    return state


def marker_spans(text: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"invalid TOML: {error}") from error

    begins: list[tuple[int, int]] = []
    ends: list[tuple[int, int]] = []
    state: str | None = None
    offset = 0
    while offset < len(text):
        line_feed = text.find("\n", offset)
        if line_feed == -1:
            line_end = len(text)
            span_end = line_end
        else:
            line_end = line_feed
            span_end = line_feed + 1
        content_end = (
            line_end
            if line_end == offset or text[line_end - 1] != "\r"
            else line_end - 1
        )
        content = text[offset:content_end]
        if state is None:
            if content == BEGIN:
                begins.append((offset, span_end))
            elif content == END:
                ends.append((offset, span_end))
        state = _scan_line(content, state)
        if line_feed == -1:
            break
        offset = span_end
    if state is not None:
        raise ValueError("unterminated TOML multiline string")
    return begins, ends


def locate_block(text: str) -> tuple[int, int] | None:
    begins, ends = marker_spans(text)
    if not begins and not ends:
        return None
    if len(begins) != 1 or len(ends) != 1 or begins[0][0] >= ends[0][0]:
        raise ValueError("duplicate, unbalanced, or reversed writing-posix-shell markers")
    return begins[0][0], ends[0][1]


def append_block(text: str, block: str) -> str:
    if not text:
        return block
    remaining = text
    trailing_line_endings = 0
    while trailing_line_endings < 2:
        if remaining.endswith("\r\n"):
            remaining = remaining[:-2]
        elif remaining.endswith("\n"):
            remaining = remaining[:-1]
        else:
            break
        trailing_line_endings += 1
    separator = "\n" * (2 - trailing_line_endings)
    return f"{text}{separator}{block}"


config = Path(os.environ["WPS_CONFIG"])
if config.is_symlink():
    raise SystemExit(f"refusing symlink Codex config: {config}")
exists = config.exists()
text = config.read_bytes().decode("utf-8") if exists else ""
try:
    span = locate_block(text)
except ValueError as error:
    raise SystemExit(f"{error} in {config}") from error

rollback = os.environ["WPS_ROLLBACK"] == "1"
template = Path(os.environ["WPS_TEMPLATE"]).read_text(encoding="utf-8")
# This is a raw-text replace over the whole TOML, not the key-scoped
# substitution the two Grok routes use (see install_grok_hooks.sh.tmpl and
# scripts/agent_plugins_install/hosts/grok.py), so every __PLUGIN_ROOT__
# occurrence gets the same, shell-quoted treatment regardless of which
# field it sits in. That is only correct because __PLUGIN_ROOT__ appears
# only inside "command" values in managed_block.toml -- a contract pinned
# by tests/install/test_hosts.py::test_codex_managed_block_only_uses_plugin_root_in_command_fields,
# not by this comment. Given that, the substitution needs both stages:
# shlex.quote first, since the result lands inside a shell command the
# gate runner executes, then json.dumps (TOML basic-string escaping is a
# subset of JSON's) to embed that shell-quoted text safely inside the TOML
# string literal that carries it.
# tests/install/test_hosts.py::test_codex_installer_command_does_not_execute_shell_metacharacters_in_plugin_root
# and each plugin's own Codex adapter test suite run the installed command
# through bash -c to prove the result is shell-safe.
shell_quoted_root = shlex.quote(os.environ["WPS_PLUGIN_ROOT"])
escaped_root = json.dumps(shell_quoted_root, ensure_ascii=False)[1:-1]
block = template.replace("__PLUGIN_ROOT__", escaped_root)
if not block.endswith("\n"):
    block += "\n"

if rollback:
    new_text = (
        append_block(text, block)
        if span is None
        else text[: span[0]] + block + text[span[1] :]
    )
else:
    if not exists or span is None:
        print(f"no legacy writing-posix-shell Codex hooks in {config}")
        raise SystemExit(0)
    new_text = text[: span[0]] + text[span[1] :]

if exists and new_text == text:
    print(f"writing-posix-shell Codex hook config already current in {config}")
    raise SystemExit(0)

config.parent.mkdir(parents=True, exist_ok=True)
old_mode = stat.S_IMODE(config.stat().st_mode) if exists else None
temporary_path: Path | None = None
try:
    with tempfile.NamedTemporaryFile(
        dir=config.parent,
        prefix=f".{config.name}.",
        suffix=".tmp",
        delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)
        temporary.write(new_text.encode("utf-8"))
    if old_mode is not None:
        temporary_path.chmod(old_mode)
    temporary_path.replace(config)
    temporary_path = None
finally:
    if temporary_path is not None:
        temporary_path.unlink(missing_ok=True)

action = "restored legacy" if rollback else "migrated legacy"
print(f"{action} writing-posix-shell Codex hooks in {config}")
PY

if [[ "$rollback" -eq 1 ]]; then
  exit 0
fi

export WPS_AGENTS_DIR="$agents_dir"
export WPS_UNINSTALL="$uninstall"

python3 <<'PY'
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
from pathlib import Path

source_dir = Path(os.environ["WPS_PLUGIN_ROOT"]) / "agents"
agents_dir = Path(os.environ["WPS_AGENTS_DIR"])
uninstall = os.environ["WPS_UNINSTALL"] == "1"
sources = sorted(source_dir.glob("*.toml"))
if not sources:
    raise SystemExit(0)

# agent-hashes.txt (written by the Codex build) lists every digest each
# shipped agent file has had. A copy whose digest is listed is an older
# shipped version, safe to refresh or remove; anything else is a local edit.
shipped: dict[str, set[str]] = {}
hashes = source_dir / "agent-hashes.txt"
if hashes.is_file():
    for line in hashes.read_text(encoding="utf-8").splitlines():
        digest, _, name = line.partition("  ")
        if name:
            shipped.setdefault(name, set()).add(digest)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_atomically(target: Path, data: bytes, mode: int) -> None:
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=target.parent, prefix=f".{target.name}.", suffix=".tmp", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(data)
        temporary_path.chmod(mode)
        temporary_path.replace(target)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


if agents_dir.is_symlink() and not agents_dir.is_dir():
    raise SystemExit(f"refusing broken symlink Codex agents directory: {agents_dir}")
kept: list[Path] = []
for source in sources:
    data = source.read_bytes()
    target = agents_dir / source.name
    if not target.exists() and not target.is_symlink():
        if uninstall:
            continue
        agents_dir.mkdir(parents=True, exist_ok=True)
        write_atomically(target, data, 0o644)
        print(f"installed Codex agent {target}")
        continue
    if target.is_symlink() or not target.is_file():
        kept.append(target)
        continue
    current = target.read_bytes()
    known = current == data or digest(current) in shipped.get(source.name, set())
    if not known:
        kept.append(target)
    elif uninstall:
        target.unlink()
        print(f"removed Codex agent {target}")
    elif current == data:
        print(f"Codex agent already current: {target}")
    else:
        write_atomically(target, data, target.stat().st_mode & 0o7777)
        print(f"updated Codex agent {target}")

for target in kept:
    advice = (
        "Delete it yourself if you no longer want it."
        if uninstall
        else "Move it aside and run the installer again to use the shipped agent."
    )
    print(
        f"kept {target}: it is not a shipped version of {target.name}, so it "
        f"may hold your own edits. {advice}",
        file=sys.stderr,
    )
if kept and not uninstall:
    raise SystemExit(1)
PY
