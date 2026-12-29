# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/shell_headers.py.tmpl
# Regenerate with: just hooks
"""Read the literal strict-mode header of a shell file, without running it."""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

    from shell_config import StrictOverride

_LONG_OPTIONS = {"errexit": "e", "nounset": "u", "pipefail": "pipefail"}
# An escaped character, a quoted run (closed or not), or any single character.
_SHELL_PIECE = re.compile(r"""\\.?|'[^']*'?|"(?:\\.|[^"\\])*(?:"|\\$|$)|.""", re.DOTALL)


@dataclass(frozen=True)
class PolicyResult:
    """A policy finding, successful check, or unsupported header."""

    status: int
    message: str


@dataclass(frozen=True)
class HeaderRules:
    """What one shell language asks of an executable's first lines."""

    label: str
    shebang: re.Pattern[str]
    required: frozenset[str]


def header_policy(
    text: str,
    path: str,
    rules: HeaderRules,
    *,
    libraries: tuple[str, ...],
    overrides: tuple[StrictOverride, ...],
) -> PolicyResult:
    """Check the supported literal strict-header grammar, without execution."""
    override = next((entry for entry in overrides if entry.path == path), None)
    required = (
        rules.required if override is None else frozenset(override.required_options)
    )
    description = f"{path!r}: required options {sorted(required)}"
    if override is not None:
        description += f"; reason: {override.reason}"
    if path in libraries:
        return _library_policy(text, path)
    if not rules.shebang.match(text.split("\n", 1)[0]):
        return PolicyResult(1, description + f"; missing {rules.label} shebang")
    enabled = _header_options(text)
    if enabled is None:
        return PolicyResult(2, description + "; unsupported set header syntax")
    missing = required.difference(enabled)
    if missing:
        return PolicyResult(
            1, description + f"; missing {sorted(missing)} before operational code"
        )
    return PolicyResult(0, description)


def _library_policy(text: str, path: str) -> PolicyResult:
    # Libraries are conservative: dynamic option manipulation cannot be
    # certified by this small parser. Function-only libraries are accepted.
    if re.search(r"(?:^|[;\n])\s*(?:set\s+[-+]|shopt\b)", text):
        return PolicyResult(1, f"{path!r}: library changes caller options")
    if re.search(r"\b(?:eval|source)\b|(?:^|[;\n])\s*\.\s", text):
        return PolicyResult(2, f"{path!r}: library option preservation needs review")
    return PolicyResult(0, f"{path!r}: library preserves caller options")


def _header_options(text: str) -> set[str] | None:
    """Return the options the header turns on, or None for syntax it cannot read."""
    enabled: set[str] = set()
    for raw in text.splitlines()[1:]:
        line = _without_header_comment(raw.strip())
        if not line:
            continue
        if not re.match(r"set(?:\s|$)", line):
            break
        if not _apply_set_line(line, enabled):
            return None
    return enabled


def _apply_set_line(line: str, enabled: set[str]) -> bool:
    # Quotes, expansions, continuations and compound statements in a set
    # header are not interpreted. shlex alone would erase those distinctions.
    if re.search(r"[\\$`'\"(){}&|<>]", line):
        return False
    commands = (shlex.split(part, comments=False) for part in line.split(";"))
    return all(
        words[0] == "set" and _set_options(words, enabled)
        for words in commands
        if words
    )


def _set_options(words: list[str], enabled: set[str]) -> bool:
    """Apply a literal, deliberately small subset of the shell's set grammar."""
    rest = iter(words[1:])
    for word in rest:
        if len(word) < 2 or word[0] not in "-+":
            return False
        names = _option_names(word[1:], rest)
        if names is None:
            return False
        if word[0] == "-":
            enabled.update(names)
        else:
            enabled.difference_update(names)
    return len(words) > 1


def _option_names(letters: str, rest: Iterator[str]) -> set[str] | None:
    """Name each option letter; each o takes its name from the next word."""
    names: set[str] = set()
    for letter in letters:
        name = _LONG_OPTIONS.get(next(rest, "")) if letter == "o" else letter
        if name not in {"e", "u", "pipefail"}:
            return None
        names.add(name)
    return names


def _without_header_comment(line: str) -> str:
    """Remove only an unquoted comment that starts at a shell word boundary."""
    for piece in _SHELL_PIECE.finditer(line):
        start = piece.start()
        if piece[0] == "#" and (
            start == 0 or line[start - 1].isspace() or line[start - 1] in ";|&()"
        ):
            return line[:start].rstrip()
    return line
