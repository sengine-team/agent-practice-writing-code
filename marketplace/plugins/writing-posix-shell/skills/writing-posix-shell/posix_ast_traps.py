"""Find exit traps that lose the script's exit status."""

from __future__ import annotations

import re

from posix_ast_nodes import (
    AstFinding,
    is_dict,
    is_list,
    node_line,
    node_uses_param,
    stmt_pure_assigns,
    word_literal,
)

_INLINE_STATUS_CAPTURE = re.compile(
    r"^\s*[A-Za-z_][A-Za-z0-9_]*=(?:'\$\?'|\"\$\?\"|\$\?|\$\{\?\})(?:\s*[;\n]|$)"
)
_INLINE_EXIT = re.compile(r"(?:[;\n]|&&|\|\|).*\bexit\b", re.DOTALL)


def check_exit_trap(
    args: list[object], line: int, funcs: dict[str, dict[str, object]]
) -> AstFinding | None:
    cleaned = args[1:] if args and word_literal(args[0]) == "--" else args
    if len(cleaned) < 2 or not any(_is_exit_signal(sig) for sig in cleaned[1:]):
        return None
    action = word_literal(cleaned[0])
    if action is None or action in {"", "-"}:
        return None
    if action in funcs:
        return _check_trap_function(action, funcs[action])
    if _INLINE_EXIT.search(action) and not _INLINE_STATUS_CAPTURE.match(action):
        return AstFinding(
            "PSH004",
            line,
            "exit trap runs commands before 'exit' without capturing '$?' first",
        )
    return None


def _func_body_stmts(func: dict[str, object]) -> list[object]:
    body = func.get("Body")
    if not is_dict(body):
        return []
    cmd = body.get("Cmd")
    if is_dict(cmd) and cmd.get("Type") == "Block":
        stmts = cmd.get("Stmts")
        return stmts if is_list(stmts) else []
    return [body]


def _stmt_captures_status(stmt: object) -> bool:
    assigns = stmt_pure_assigns(stmt)
    return assigns is not None and any(
        is_dict(item) and node_uses_param(item.get("Value"), "?", stop_scopes=True)
        for item in assigns
    )


def _exit_with_status_line(stmts: list[object]) -> int | None:
    for stmt in stmts[1:]:
        if not is_dict(stmt):
            continue
        cmd = stmt.get("Cmd")
        args = (
            cmd.get("Args") if is_dict(cmd) and cmd.get("Type") == "CallExpr" else None
        )
        if (
            is_list(args)
            and len(args) >= 2
            and word_literal(args[0]) == "exit"
            and node_uses_param(args[1], "?", stop_scopes=True)
        ):
            return node_line(stmt)
    return None


def _check_trap_function(action: str, func: dict[str, object]) -> AstFinding | None:
    stmts = _func_body_stmts(func)
    if not stmts or not _stmt_captures_status(stmts[0]):
        return AstFinding(
            "PSH004",
            node_line(func),
            f"exit trap handler '{action}' does not capture '$?' as its first statement",
        )
    clobber_line = _exit_with_status_line(stmts)
    if clobber_line is None:
        return None
    return AstFinding(
        "PSH004",
        clobber_line,
        f"exit trap handler '{action}' calls 'exit $?' instead of exiting with the saved status",
    )


def _is_exit_signal(raw: object) -> bool:
    sig = word_literal(raw)
    return sig is not None and (sig == "0" or sig.upper() == "EXIT")
