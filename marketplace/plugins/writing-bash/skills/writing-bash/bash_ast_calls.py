"""Rules for one Bash command: eval, trap, sed and unguarded path operands."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from bash_ast_nodes import command_of, line_of, literal, walk

if TYPE_CHECKING:
    from collections.abc import Sequence

    from bash_ast_nodes import Node

_EXIT_RE = re.compile(r"(?:^|[;&|(\s])exit\s+[0-9]+\b")
_PATH_COMMANDS = frozenset({"cp", "mv", "rm", "ln", "cat"})
_EXPANSIONS = frozenset({"ParamExp", "CmdSubst", "ArithmExp", "ProcSubst"})


def check_call(call: Node) -> str | None:
    """Return what is wrong with one command, without its line number."""
    name, operands = command_of(call)
    if name == "eval" and _expands(operands):
        return "dynamic eval enables injection; use an argument array"
    if name == "trap" and len(operands) >= 2:
        return _check_trap(operands)
    if name == "sed":
        return _check_sed(operands)
    return _check_paths(name, operands) if name in _PATH_COMMANDS else None


def _expands(node: object) -> bool:
    return any(found.get("Type") in _EXPANSIONS for found in walk(node))


def _check_trap(operands: list[Any]) -> str | None:
    handler = literal(operands[0])
    signals = {literal(operand) for operand in operands[1:]}
    if signals & {"EXIT", "0"} and handler and _EXIT_RE.search(handler):
        return "EXIT trap hardcodes exit status and masks failures"
    if _expands(operands[0]):
        return "trap handler expands at registration; single-quote it"
    return None


def _check_sed(operands: list[Any]) -> str | None:
    for operand in operands:
        text = literal(operand) or ""
        if text == "--":
            return None
        if text.startswith(("-i", "--in-place")):
            return "sed -i is non-portable (GNU vs BSD); stage via mktemp"
    return None


def _check_paths(name: str, operands: list[Any]) -> str | None:
    for operand in operands:
        text = literal(operand) or ""
        if text == "--":
            return None
        if not text.startswith("-") and _starts_with_variable(operand):
            return f"{name} variable path without '--'; pass '--' before paths"
    return None


def _starts_with_variable(word: Node) -> bool:
    first = _first_part(word)
    if first.get("Type") == "DblQuoted":
        first = _first_part(first)
    return first.get("Type") == "ParamExp"


def _first_part(word: Node) -> Node:
    parts: list[Node] = word.get("Parts") or [{}]
    return parts[0]


def shell_options(nodes: Sequence[Node]) -> set[str]:
    """Name every option that some shopt command turns on."""
    enabled: set[str] = set()
    for call in nodes:
        if call.get("Type") != "CallExpr" or command_of(call)[0] != "shopt":
            continue
        words = [literal(word) or "" for word in command_of(call)[1]]
        if any(word.startswith("-") and "s" in word[1:] for word in words):
            enabled.update(word for word in words if word and word[0] != "-")
    return enabled


def located(node: Node, message: str) -> str:
    return f"line {line_of(node)}: {message}"
