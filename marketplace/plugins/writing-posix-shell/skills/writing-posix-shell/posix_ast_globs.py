"""Find for loops that run once on a glob that matched nothing."""

from __future__ import annotations

from posix_ast_nodes import (
    AstFinding,
    is_dict,
    is_list,
    node_line,
    node_uses_param,
    word_literal,
)

_FILE_TEST_OPS = frozenset(
    {"-e", "-f", "-d", "-L", "-h", "-r", "-w", "-x", "-s", "-p", "-c", "-b", "-S"}
)
_GLOB_CHARS = frozenset({"*", "?", "["})


def check_unmatched_glob(clause: dict[str, object]) -> AstFinding | None:
    loop = clause.get("Loop")
    if not is_dict(loop) or loop.get("Type") != "WordIter":
        return None
    items = loop.get("Items")
    if not is_list(items) or not any(_word_has_glob(item) for item in items):
        return None
    name_node = loop.get("Name")
    var = name_node.get("Value") if is_dict(name_node) else None
    if not isinstance(var, str):
        return None
    body = clause.get("Do")
    if is_list(body) and body and _stmt_guards_var(body[0], var):
        return None
    return AstFinding(
        "PSH002",
        node_line(clause),
        f"unmatched glob in 'for {var}' loop; guard with '[ -e \"${var}\" ] || [ -L \"${var}\" ] || continue'",
    )


def _word_has_glob(word: object) -> bool:
    if not is_dict(word):
        return False
    parts = word.get("Parts")
    if not is_list(parts):
        return False
    for part in parts:
        if is_dict(part) and part.get("Type") == "Lit":
            val = part.get("Value")
            if isinstance(val, str) and any(ch in _GLOB_CHARS for ch in val):
                return True
    return False


def _call_is_file_guard(node: dict[str, object], var: str) -> bool:
    args = node.get("Args")
    if not is_list(args) or not args or word_literal(args[0]) not in {"[", "test"}:
        return False
    has_op = any(word_literal(arg) in _FILE_TEST_OPS for arg in args[1:])
    return has_op and any(node_uses_param(arg, var) for arg in args[1:])


def _stmt_guards_var(node: object, var: str) -> bool:
    if is_list(node):
        return any(_stmt_guards_var(item, var) for item in node)
    if not is_dict(node):
        return False
    kind = node.get("Type")
    if kind == "CaseClause":
        return node_uses_param(node.get("Word"), var)
    if kind == "CallExpr":
        return _call_is_file_guard(node, var)
    if kind == "BinaryCmd":
        return _stmt_guards_var(node.get("X"), var) or _stmt_guards_var(
            node.get("Y"), var
        )
    target = node.get("Cond") if kind == "IfClause" else node.get("Cmd")
    return _stmt_guards_var(target, var)
