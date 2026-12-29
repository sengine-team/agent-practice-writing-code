"""Find conditions that hide or reset an exit status."""

from __future__ import annotations

from posix_ast_nodes import (
    AstFinding,
    is_dict,
    is_list,
    node_line,
    node_uses_param,
    stmt_pure_assigns,
    word_literal,
)


def check_if_negated(clause: dict[str, object]) -> AstFinding | None:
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


def check_and_or(cmd: dict[str, object]) -> list[AstFinding]:
    """Find '|| true' and '! cmd && ... $?'."""
    op, left, right = cmd.get("Op"), cmd.get("X"), cmd.get("Y")
    if op == "||" and _is_noop_call(right):
        return [
            AstFinding(
                "PSH005",
                node_line(cmd),
                "blanket '|| true'/'|| :' masks failures; handle expected status explicitly",
            )
        ]
    if op != "&&" or not is_dict(left) or left.get("Negated") is not True:
        return []
    if not is_dict(right) or not node_uses_param(right, "?", stop_scopes=True):
        return []
    return [
        AstFinding(
            "PSH008",
            node_line(right),
            "'! cmd && ...' resets '$?' to 0; capture '$?' in an else-branch instead",
        )
    ]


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
