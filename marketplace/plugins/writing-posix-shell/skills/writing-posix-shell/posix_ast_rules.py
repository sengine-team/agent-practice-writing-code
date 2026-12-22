"""Deterministic POSIX.1-2017 AST rule pack over shfmt -ln posix --to-json output.

Pure standard library, single pass over the already-parsed AST, zero subprocesses.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from posix_ast_calls import (
    AstFinding,
    WalkContext,
    check_call_rules,
    is_dict,
    is_list,
    node_line,
    node_uses_param,
    stmt_pure_assigns,
    word_literal,
)

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["AstFinding", "check_ast"]

_FILE_TEST_OPS = frozenset(
    {"-e", "-f", "-d", "-L", "-h", "-r", "-w", "-x", "-s", "-p", "-c", "-b", "-S"}
)
_GLOB_CHARS = frozenset({"*", "?", "["})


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


def _collect_functions(tree: object, funcs: dict[str, dict[str, object]]) -> None:
    if is_list(tree):
        for child in tree:
            _collect_functions(child, funcs)
        return
    if not is_dict(tree):
        return
    if tree.get("Type") == "FuncDecl":
        name = tree.get("Name")
        if is_dict(name):
            func_name = name.get("Value")
            if isinstance(func_name, str):
                funcs[func_name] = tree
    for child in tree.values():
        _collect_functions(child, funcs)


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


def _check_unmatched_glob(clause: dict[str, object]) -> AstFinding | None:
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
        f'unmatched glob in \'for {var}\' loop; guard with \'[ -e "${var}" ] || [ -L "${var}" ] || continue\'',
    )


def _has_cmd_subst(node: object) -> bool:
    if is_list(node):
        return any(_has_cmd_subst(item) for item in node)
    if not is_dict(node):
        return False
    return node.get("Type") == "CmdSubst" or any(
        _has_cmd_subst(child) for child in node.values()
    )


def _is_pure_assignment(stmt: object) -> bool:
    assigns = stmt_pure_assigns(stmt)
    return assigns is not None and not _has_cmd_subst(assigns)


def _check_if_negated(clause: dict[str, object]) -> AstFinding | None:
    cond = clause.get("Cond")
    if not is_list(cond) or not cond:
        return None
    last_cond = cond[-1]
    if not is_dict(last_cond) or last_cond.get("Negated") is not True:
        return None
    then_stmts = clause.get("Then")
    if not is_list(then_stmts):
        return None
    for stmt in then_stmts:
        if is_dict(stmt) and node_uses_param(stmt, "?", stop_scopes=True):
            return AstFinding(
                "PSH008",
                node_line(stmt),
                "'if ! ...' resets '$?' to 0 in its then-branch; use 'if cmd; then :; else status=$?; ...; fi'",
            )
        if not _is_pure_assignment(stmt):
            break
    return None


def _is_noop_call(stmt: object) -> bool:
    if not is_dict(stmt):
        return False
    cmd = stmt.get("Cmd")
    if not is_dict(cmd) or cmd.get("Type") != "CallExpr":
        return False
    if is_list(cmd.get("Assigns")) and cmd["Assigns"]:
        return False
    args = cmd.get("Args")
    return is_list(args) and len(args) == 1 and word_literal(args[0]) in {"true", ":"}


def _walk_substs(node: object, ctx: WalkContext, findings: list[AstFinding]) -> None:
    if is_list(node):
        for item in node:
            _walk_substs(item, ctx, findings)
        return
    if not is_dict(node):
        return
    if node.get("Type") == "CmdSubst":
        inner = WalkContext(ctx.funcs, in_func=ctx.in_func, checked=False)
        _walk_stmt_list(node.get("Stmts"), inner, findings)
        return
    for child in node.values():
        _walk_substs(child, ctx, findings)


def _walk_stmt_list(
    stmts: object,
    ctx: WalkContext,
    findings: list[AstFinding],
    *,
    last_checked: bool = False,
) -> None:
    if not is_list(stmts):
        return
    last_index = len(stmts) - 1
    for index, stmt in enumerate(stmts):
        if is_dict(stmt):
            stmt_ctx = WalkContext(
                ctx.funcs,
                in_func=ctx.in_func,
                checked=last_checked if index == last_index else False,
            )
            _walk_stmt(stmt, stmt_ctx, findings)


def _walk_call(
    cmd: dict[str, object], ctx: WalkContext, findings: list[AstFinding]
) -> None:
    findings.extend(check_call_rules(cmd, ctx))
    _walk_substs(cmd.get("Assigns"), ctx, findings)
    _walk_substs(cmd.get("Args"), ctx, findings)


def _walk_if(
    clause: dict[str, object], ctx: WalkContext, findings: list[AstFinding]
) -> None:
    neg_finding = _check_if_negated(clause)
    if neg_finding is not None:
        findings.append(neg_finding)
    _walk_stmt_list(clause.get("Cond"), ctx, findings, last_checked=True)
    _walk_stmt_list(clause.get("Then"), ctx, findings)
    else_branch = clause.get("Else")
    if is_dict(else_branch):
        _walk_if(else_branch, ctx, findings)


def _walk_binary(
    cmd: dict[str, object], ctx: WalkContext, findings: list[AstFinding]
) -> None:
    op = cmd.get("Op")
    left = cmd.get("X")
    right = cmd.get("Y")
    if op == "||" and _is_noop_call(right):
        findings.append(
            AstFinding(
                "PSH005",
                node_line(cmd),
                "blanket '|| true'/'|| :' masks failures; handle expected status explicitly",
            )
        )
    if (
        op == "&&"
        and is_dict(left)
        and left.get("Negated") is True
        and is_dict(right)
        and node_uses_param(right, "?", stop_scopes=True)
    ):
        findings.append(
            AstFinding(
                "PSH008",
                node_line(right),
                "'! cmd && ...' resets '$?' to 0; capture '$?' in an else-branch instead",
            )
        )
    if is_dict(left):
        _walk_stmt(
            left,
            WalkContext(ctx.funcs, in_func=ctx.in_func, checked=op in {"&&", "||"}),
            findings,
        )
    if is_dict(right):
        _walk_stmt(right, ctx, findings)


def _walk_while(
    cmd: dict[str, object], ctx: WalkContext, findings: list[AstFinding]
) -> None:
    _walk_stmt_list(cmd.get("Cond"), ctx, findings, last_checked=True)
    _walk_stmt_list(cmd.get("Do"), ctx, findings)


def _walk_for(
    cmd: dict[str, object], ctx: WalkContext, findings: list[AstFinding]
) -> None:
    glob_finding = _check_unmatched_glob(cmd)
    if glob_finding is not None:
        findings.append(glob_finding)
    _walk_substs(cmd.get("Loop"), ctx, findings)
    _walk_stmt_list(cmd.get("Do"), ctx, findings)


def _walk_case(
    cmd: dict[str, object], ctx: WalkContext, findings: list[AstFinding]
) -> None:
    _walk_substs(cmd.get("Word"), ctx, findings)
    items = cmd.get("Items")
    if is_list(items):
        for item in items:
            if is_dict(item):
                _walk_stmt_list(item.get("Stmts"), ctx, findings)


def _walk_block(
    cmd: dict[str, object], ctx: WalkContext, findings: list[AstFinding]
) -> None:
    stmts = cmd.get("Stmts")
    single_checked = ctx.checked and is_list(stmts) and len(stmts) == 1
    _walk_stmt_list(stmts, ctx, findings, last_checked=single_checked)


def _walk_func(
    cmd: dict[str, object], ctx: WalkContext, findings: list[AstFinding]
) -> None:
    body = cmd.get("Body")
    if is_dict(body):
        _walk_stmt(body, WalkContext(ctx.funcs, in_func=True, checked=False), findings)


_CMD_HANDLERS: dict[
    str, Callable[[dict[str, object], WalkContext, list[AstFinding]], None]
] = {
    "CallExpr": _walk_call,
    "BinaryCmd": _walk_binary,
    "IfClause": _walk_if,
    "WhileClause": _walk_while,
    "ForClause": _walk_for,
    "CaseClause": _walk_case,
    "Block": _walk_block,
    "Subshell": _walk_block,
    "FuncDecl": _walk_func,
}


def _walk_stmt(
    stmt: dict[str, object], ctx: WalkContext, findings: list[AstFinding]
) -> None:
    _walk_substs(stmt.get("Redirs"), ctx, findings)
    cmd = stmt.get("Cmd")
    if not is_dict(cmd):
        return
    kind = cmd.get("Type")
    handler = _CMD_HANDLERS.get(kind) if isinstance(kind, str) else None
    if handler is None:
        return
    effective = WalkContext(
        ctx.funcs,
        in_func=ctx.in_func,
        checked=ctx.checked or stmt.get("Negated") is True,
    )
    handler(cmd, effective, findings)


def check_ast(tree: object) -> list[AstFinding]:
    """Run the 8 deterministic POSIX sh AST checks on a parsed shfmt JSON tree."""
    if not is_dict(tree):
        return []
    funcs: dict[str, dict[str, object]] = {}
    _collect_functions(tree, funcs)
    findings: list[AstFinding] = []
    _walk_stmt_list(tree.get("Stmts"), WalkContext(funcs), findings)
    return findings
