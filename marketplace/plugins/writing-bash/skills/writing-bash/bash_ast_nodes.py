"""Read shfmt --to-json trees for the Bash AST rules."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from shell_values import is_object_list, is_object_table

if TYPE_CHECKING:
    from collections.abc import Iterator

Node = dict[str, Any]


def walk(node: object) -> Iterator[Node]:
    if is_object_table(node):
        yield node
        for child in node.values():
            yield from walk(child)
    elif is_object_list(node):
        for item in node:
            yield from walk(item)


def calls(node: object) -> Iterator[Node]:
    """Yield every simple command under a node."""
    return (found for found in walk(node) if found.get("Type") == "CallExpr")


def literal(word: object) -> str | None:
    """Return a word's fixed text; an empty quoted string counts as text."""
    if not is_object_table(word):
        return None
    if word.get("Type") in {"Lit", "SglQuoted"}:
        return str(word.get("Value", ""))
    word_parts = word.get("Parts")
    parts = [literal(part) for part in word_parts] if is_object_list(word_parts) else []
    known = [part for part in parts if part is not None]
    return "".join(known) if known and len(known) == len(parts) else None


def line_of(node: object) -> int:
    for found in walk(node):
        position = found.get("Pos")
        line = position.get("Line") if is_object_table(position) else None
        if isinstance(line, int):
            return line
    return 0


def command_of(call: Node) -> tuple[str | None, list[Any]]:
    """Return the command name and its operands, past command and builtin."""
    words = list(call.get("Args") or [])
    while words and literal(words[0]) in {"builtin", "command"}:
        words = _after_options(words[1:])
    return (literal(words[0]), words[1:]) if words else (None, [])


def _after_options(words: list[Any]) -> list[Any]:
    for index, word in enumerate(words):
        text = literal(word) or ""
        if not text.startswith("-"):
            return words[index:]
        if text == "--":
            return words[index + 1 :]
    return []
