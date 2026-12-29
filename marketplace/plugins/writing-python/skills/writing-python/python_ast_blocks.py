"""Rules about a function, a loop or a module body, as (line, rule) pairs."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from python_ast_names import has_dict_str_any, is_io, last_name

if TYPE_CHECKING:
    from collections.abc import Iterator

    Function = ast.FunctionDef | ast.AsyncFunctionDef

_CONSTANT_TIME = frozenset({"__len__", "__bool__", "__hash__", "__repr__", "__str__"})
_MUTATORS = frozenset({"remove", "pop", "append", "extend", "insert", "clear", "discard", "add", "update"})


def function_findings(node: Function) -> Iterator[tuple[int, str]]:
    args = [*node.args.posonlyargs, *node.args.args]
    if len([arg for arg in args if arg.arg not in {"self", "cls"}]) >= 5 or len(node.args.defaults) >= 3:
        yield node.lineno, "high-arity-positional"
    annotations = [arg.annotation for arg in (*args, *node.args.kwonlyargs)] + [node.returns]
    for annotation in annotations:
        if annotation is not None and has_dict_str_any(annotation):
            yield annotation.lineno, "dict-str-any"
    if _must_be_cheap(node):
        yield from _io_calls(node, "property-io")


def _must_be_cheap(node: Function) -> bool:
    return node.name in _CONSTANT_TIME or any(last_name(d) == "property" for d in node.decorator_list)


def _io_calls(root: ast.AST, rule: str) -> Iterator[tuple[int, str]]:
    for node in ast.walk(root):
        if isinstance(node, ast.Call) and is_io(node):
            yield node.lineno, rule


def import_time_findings(body: list[ast.stmt]) -> Iterator[tuple[int, str]]:
    """Find I/O that runs on import, outside TYPE_CHECKING and __name__ blocks."""
    for statement in body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if not isinstance(statement, ast.If):
            yield from _io_calls(statement, "import-time-io")
            continue
        test = ast.unparse(statement.test)
        if "TYPE_CHECKING" not in test and "__name__" not in test:
            yield from import_time_findings(statement.body + statement.orelse)


def loop_findings(node: ast.For) -> Iterator[tuple[int, str]]:
    """Find changes to the collection that the loop is walking."""
    if not isinstance(node.iter, ast.Name):
        return
    for child in ast.walk(node):
        for line, changed in _changed_values(child):
            if isinstance(changed, ast.Name) and changed.id == node.iter.id:
                yield line, "mutate-while-iterating"


def _changed_values(node: ast.AST) -> Iterator[tuple[int, ast.expr]]:
    """Yield the line and the value that a mutating method call or a del statement changes."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr in _MUTATORS:
            yield node.lineno, node.func.value
    elif isinstance(node, ast.Delete):
        yield from ((node.lineno, t.value) for t in node.targets if isinstance(t, ast.Subscript))
