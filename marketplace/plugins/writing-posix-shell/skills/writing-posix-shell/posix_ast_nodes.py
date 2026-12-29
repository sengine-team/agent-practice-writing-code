"""Read shfmt JSON nodes for the POSIX AST rules."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeGuard


@dataclass(frozen=True)
class AstFinding:
    """One deterministic POSIX AST finding."""

    code: str
    line: int
    message: str


@dataclass(frozen=True)
class WalkContext:
    """Traversal state passed through AST checks."""

    funcs: dict[str, dict[str, object]]
    in_func: bool = False
    checked: bool = False


def stmt_pure_assigns(stmt: object) -> list[object] | None:
    """Return CallExpr.Assigns when *stmt* has assignments and no command args."""
    if not is_dict(stmt):
        return None
    cmd = stmt.get("Cmd")
    if not is_dict(cmd) or cmd.get("Type") != "CallExpr":
        return None
    if is_list(cmd.get("Args")) and cmd["Args"]:
        return None
    assigns = cmd.get("Assigns")
    return assigns if is_list(assigns) and assigns else None


def is_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def is_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def node_line(node: dict[str, object]) -> int:
    pos = node.get("Pos")
    if is_dict(pos):
        line = pos.get("Line")
        if isinstance(line, int):
            return line
    return 1


def word_literal(node: object) -> str | None:
    if not is_dict(node):
        return None
    kind = node.get("Type")
    if kind in {"Lit", "SglQuoted"}:
        val = node.get("Value", "")
        return val if isinstance(val, str) else None
    if kind is not None and kind != "DblQuoted":
        return None
    parts = node.get("Parts")
    if not is_list(parts):
        return "" if kind == "DblQuoted" else None
    fragments = [word_literal(part) for part in parts]
    if any(frag is None for frag in fragments):
        return None
    return "".join(frag for frag in fragments if frag is not None)


def node_uses_param(
    node: object, param_name: str, *, stop_scopes: bool = False
) -> bool:
    if is_list(node):
        return any(
            node_uses_param(item, param_name, stop_scopes=stop_scopes) for item in node
        )
    if not is_dict(node):
        return False
    kind = node.get("Type")
    if stop_scopes and kind in {"CmdSubst", "FuncDecl", "Subshell"}:
        return False
    if kind == "ParamExp":
        param = node.get("Param")
        return is_dict(param) and param.get("Value") == param_name
    return any(
        node_uses_param(child, param_name, stop_scopes=stop_scopes)
        for child in node.values()
    )
