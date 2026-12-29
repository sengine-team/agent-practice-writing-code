"""Deterministic POSIX.1-2017 AST rule pack over shfmt -ln posix --to-json output.

Pure standard library, single pass over the already-parsed AST, zero subprocesses.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from posix_ast_calls import check_call_rules
from posix_ast_globs import check_unmatched_glob
from posix_ast_nodes import (
    AstFinding,
    WalkContext,
    is_dict,
    is_list,
)
from posix_ast_status import check_and_or, check_if_negated

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["AstFinding", "check_ast"]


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
    neg_finding = check_if_negated(clause)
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
    findings.extend(check_and_or(cmd))
    left, right = cmd.get("X"), cmd.get("Y")
    if is_dict(left):
        _walk_stmt(
            left,
            WalkContext(
                ctx.funcs, in_func=ctx.in_func, checked=cmd.get("Op") in {"&&", "||"}
            ),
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
    glob_finding = check_unmatched_glob(cmd)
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
