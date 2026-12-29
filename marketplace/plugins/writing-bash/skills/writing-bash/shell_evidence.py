# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/shell_evidence.py.tmpl
# Regenerate with: just hooks
"""What a shell file's own text and name say about its dialect."""

from __future__ import annotations

import re
import shlex
from pathlib import Path

_SHELLCHECK = re.compile(
    r"^\s*#\s*shellcheck\s+shell\s*=\s*([A-Za-z0-9_-]+)", re.MULTILINE
)
# Reasons that mean the file says nothing, so a project declaration may decide.
NO_EVIDENCE = (
    "ambiguous .sh suffix without shell evidence",
    "no static shell evidence",
)
_SUFFIXES = (
    (".bash", ("bash", "Bash suffix")),
    (".bats", ("bats", "Bats suffix")),
    (".sh", ("unknown", NO_EVIDENCE[0])),
)


def static_evidence(relative_path: str, content: str) -> tuple[str, str]:
    """Return the dialect and the reason for it."""
    shebang = _shell_from_shebang(content.split("\n", maxsplit=1)[0])
    # A directive alone identifies shell candidates, not arbitrary source/docs.
    # Explicit [files] entries and actual shell shebangs remain authoritative.
    eligible = Path(relative_path).suffix in {"", ".sh", ".bash", ".bats"} or (
        shebang is not None and shebang[0] in {"bash", "posix", "bats"}
    )
    directive = _directive_dialect(content) if eligible else None
    if shebang is not None and directive is not None and shebang[0] != directive[0]:
        return "unknown", "conflicting shebang and ShellCheck directive"
    return shebang or directive or _suffix_evidence(relative_path)


def _suffix_evidence(relative_path: str) -> tuple[str, str]:
    for suffix, evidence in _SUFFIXES:
        if relative_path.endswith(suffix):
            return evidence
    return "unknown", NO_EVIDENCE[1]


def _shell_from_shebang(line: str) -> tuple[str, str] | None:
    if not line.startswith("#!"):
        return None
    try:
        words = shlex.split(line[2:].strip())
    except ValueError:
        return None
    if not words:
        return None
    program = Path(words[0]).name
    if program == "env":
        words = _env_command(words[1:])
        if not words:
            return None
        program = Path(words[0]).name
    return _dialect_for_program(program)


def _env_command(words: list[str]) -> list[str]:
    if not words:
        return []
    if words[0] == "-S":
        return words[1:]
    while words and (words[0].startswith("-") or "=" in words[0]):
        if words[0] == "--":
            return words[1:]
        words = words[1:]
    return words


def _dialect_for_program(program: str) -> tuple[str, str]:
    if program == "bash":
        return "bash", "recognized Bash shebang"
    if program in {"sh", "dash", "ash"}:
        return "posix", "recognized POSIX shebang"
    if program == "bats":
        return "bats", "recognized Bats shebang"
    return "other", f"unsupported shell shebang: {program}"


def _directive_dialect(text: str) -> tuple[str, str] | None:
    # Only the initial blank/comment header is metadata. Once code begins,
    # directives can be quoted strings, heredoc data, or examples in documents.
    for line in text.splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            break
        match = _SHELLCHECK.match(line)
        if match is not None:
            dialect, reason = _dialect_for_program(match.group(1))
            if dialect == "other":
                return dialect, reason.replace("shebang", "ShellCheck directive")
            return dialect, f"recognized {dialect} ShellCheck directive"
    return None
