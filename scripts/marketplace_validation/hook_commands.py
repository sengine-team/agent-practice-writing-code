"""Checks on the script file a Codex hook command runs."""

from __future__ import annotations

import re
from pathlib import Path

# Matcher tokens this marketplace's own hook manifests actually use, across
# every host flavor (claude/codex/grok) and every plugin that ships one. A
# matcher names the tools a tool-invocation hook fires for; a token outside
# this vocabulary (e.g. "TOTALLY_WRONG") is not a plausible tool-name pattern
# even though it may be syntactically tidy.
CODEX_HOOK_MATCHER_TOKENS: frozenset[str] = frozenset(
    {
        "apply_patch",
        "write",
        "search_replace",
        "Write",
        "Edit",
        "MultiEdit",
        "NotebookEdit",
        "*",
    }
)

# Matches the first path-like argument passed to a script interpreter in a
# hook command, e.g. `bash "${CLAUDE_PLUGIN_ROOT}/hooks/common/x.sh"` or the
# unsafe `bash /etc/passwd`. Commands that never invoke an interpreter with a
# file argument (e.g. a bare `printf`) have nothing to check here.
_HOOK_COMMAND_FILE_RE = re.compile(
    r"""\b(?:bash|sh|python3?|node)\s+"?(\$\{CLAUDE_PLUGIN_ROOT\}[^"'\s]*|\.{0,2}/[^"'\s]+)"?"""
)


def is_plausible_hook_matcher(matcher: str) -> bool:
    if not matcher:
        return False
    return all(token in CODEX_HOOK_MATCHER_TOKENS for token in matcher.split("|"))


def hook_command_file_reference(command: str) -> str | None:
    match = _HOOK_COMMAND_FILE_RE.search(command)
    if match is None:
        return None
    return match.group(1)


def resolve_hook_command_reference(token: str, plugin_root: Path) -> Path:
    if token.startswith("${CLAUDE_PLUGIN_ROOT}"):
        rel = token[len("${CLAUDE_PLUGIN_ROOT}") :].lstrip("/")
        return (plugin_root / rel).resolve(strict=False)
    candidate = Path(token)
    if not candidate.is_absolute():
        candidate = plugin_root / candidate
    return candidate.resolve(strict=False)


def validate_codex_hook_command_target(
    command: str, plugin_root: Path, context: str, errors: list[str]
) -> None:
    """A hook command that invokes a script file must point at a file that
    exists inside this plugin, not an arbitrary path. Commands with no file
    reference at all (e.g. a bare shell builtin) have nothing to check."""
    token = hook_command_file_reference(command)
    if token is None:
        return
    candidate = resolve_hook_command_reference(token, plugin_root)
    try:
        candidate.relative_to(plugin_root.resolve())
    except ValueError:
        errors.append(f"{context} command must reference a file inside the plugin")
        return
    if not candidate.is_file():
        errors.append(f"{context} command references a file that does not exist")
