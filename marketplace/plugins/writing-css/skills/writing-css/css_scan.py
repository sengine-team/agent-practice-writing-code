"""Blank out what CSS checks must ignore, and find blocks and declarations."""

from __future__ import annotations

import re

_IGNORED = re.compile(
    r"""/\*.*?(?:\*/|\Z)"""
    r"""|"(?:\\.?|[^"\\])*(?:"|\Z)"""
    r"""|'(?:\\.?|[^'\\])*(?:'|\Z)""",
    re.DOTALL,
)
_VISIBLE = re.compile(r"[^\n]")


def blank_comments_and_strings(text: str) -> str:
    """Replace comments and strings with spaces, keeping every line and offset."""
    return _IGNORED.sub(lambda match: _VISIBLE.sub(" ", match[0]), text)


def closing_parenthesis(text: str, start: int) -> int | None:
    """Return where the parenthesis opened just before start is closed."""
    depth = 1
    for index in range(start, len(text)):
        if text[index] == "(":
            depth += 1
        elif text[index] == ")":
            depth -= 1
        if depth == 0:
            return index
    return None


def line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def own_declarations(block: str) -> list[tuple[str, int]]:
    items: list[tuple[str, int]] = []
    depth = 0
    start = 0
    for index, char in enumerate(block):
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(depth - 1, 0)
        elif char == ";" and depth == 0:
            items.append((block[start:index], start))
            start = index + 1
    tail = block[start:]
    if tail.strip():
        items.append((tail, start))
    return items


def blocks(text: str) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    starts: list[int] = []
    for index, char in enumerate(text):
        if char == "{":
            starts.append(index + 1)
        elif char == "}" and starts:
            start = starts.pop()
            found.append((text[start:index], start))
    return found
