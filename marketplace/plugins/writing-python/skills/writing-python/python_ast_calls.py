"""Rules about one call: suppress, groupby, setdefault and open without an encoding."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from python_ast_names import dotted_name, last_name, method_name

if TYPE_CHECKING:
    from collections.abc import Iterator

_EMPTY_BUILTINS = frozenset({"list", "dict", "set", "tuple"})
_TEXT_METHODS = frozenset({"open", "read_text", "write_text"})


def call_rules(node: ast.Call) -> Iterator[str]:
    """Yield the name of each rule this call breaks."""
    if _suppresses_every_error(node):
        yield "broad-contextlib-suppress"
    if _lists_groupby(node):
        yield "list-groupby"
    if _is_live_setdefault(node):
        yield "live-setdefault"
    if _opens_without_encoding(node):
        yield "open-missing-encoding"


def _suppresses_every_error(node: ast.Call) -> bool:
    if dotted_name(node.func) not in {"suppress", "contextlib.suppress"}:
        return False
    return any(last_name(arg) in {"Exception", "BaseException"} for arg in node.args)


def _lists_groupby(node: ast.Call) -> bool:
    if dotted_name(node.func) != "list" or len(node.args) != 1:
        return False
    inner = node.args[0]
    return isinstance(inner, ast.Call) and dotted_name(inner.func) in {"groupby", "itertools.groupby"}


def _is_live_setdefault(node: ast.Call) -> bool:
    """Find a default that is built on every call, even when the key is present."""
    if method_name(node) != "setdefault" or len(node.args) != 2:
        return False
    default = node.args[1]
    if not isinstance(default, ast.Call):
        return False
    if dotted_name(default.func) not in _EMPTY_BUILTINS:
        return True
    return bool(default.args or default.keywords)


def _opens_without_encoding(node: ast.Call) -> bool:
    if dotted_name(node.func) != "open" and method_name(node) not in _TEXT_METHODS:
        return False
    return not any(kw.arg == "encoding" for kw in node.keywords) and not _is_binary(node)


def _is_binary(node: ast.Call) -> bool:
    mode = next((kw.value for kw in node.keywords if kw.arg == "mode"), _positional_mode(node))
    return isinstance(mode, ast.Constant) and isinstance(mode.value, str) and "b" in mode.value


def _positional_mode(node: ast.Call) -> ast.expr | None:
    """Return the mode argument: second in open(path, mode), first in path.open(mode)."""
    if isinstance(node.func, ast.Name) and node.func.id == "open" and len(node.args) >= 2:
        return node.args[1]
    if method_name(node) == "open" and node.args:
        return node.args[0]
    return None
