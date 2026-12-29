"""Name what a Python AST node refers to: dotted names, I/O calls and dict[str, Any]."""

from __future__ import annotations

import ast

_IO_EXACT = frozenset({"open", "urllib.request.urlopen", "socket.create_connection"})
_IO_MODULES = frozenset({"subprocess", "requests", "httpx"})
_IO_FUNCTIONS = frozenset(
    {
        *("run", "Popen", "call", "check_call", "check_output"),
        *("get", "post", "put", "delete", "patch", "head", "request"),
        *("Session", "Client", "AsyncClient"),
    }
)
_IO_METHODS = frozenset({"open", "read_text", "read_bytes", "write_text", "write_bytes"})
_DICT_TYPES = frozenset({"dict", "Dict", "Mapping", "MutableMapping"})


def dotted_name(node: ast.AST) -> str:
    """Return a.b.c for a name or attribute; an attribute of any other value is c alone."""
    if isinstance(node, ast.Name):
        return node.id
    if not isinstance(node, ast.Attribute):
        return ""
    owner = dotted_name(node.value)
    return f"{owner}.{node.attr}" if owner else node.attr


def last_name(node: ast.AST) -> str:
    return dotted_name(node).rsplit(".", 1)[-1]


def method_name(call: ast.Call) -> str:
    """Return the attribute a call goes through, or "" for a plain function call."""
    return call.func.attr if isinstance(call.func, ast.Attribute) else ""


def is_io(call: ast.Call) -> bool:
    name = dotted_name(call.func)
    module, _, function = name.rpartition(".")
    if name in _IO_EXACT or method_name(call) in _IO_METHODS:
        return True
    return module in _IO_MODULES and function in _IO_FUNCTIONS


def has_dict_str_any(node: ast.AST) -> bool:
    """Say whether an annotation holds dict[str, Any], or a mapping like it, at any depth."""
    return any(_is_dict_str_any(child) for child in ast.walk(node))


def _is_dict_str_any(node: ast.AST) -> bool:
    if not isinstance(node, ast.Subscript) or last_name(node.value) not in _DICT_TYPES:
        return False
    if not isinstance(node.slice, ast.Tuple) or len(node.slice.elts) != 2:
        return False
    key, value = node.slice.elts
    return dotted_name(key) == "str" and last_name(value) == "Any"
