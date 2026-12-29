"""Call-level POSIX.1-2017 AST checks (flags, cd, trap, eval, read, dot-source)."""

from __future__ import annotations

from pathlib import Path

from posix_ast_flags import check_flags
from posix_ast_nodes import (
    AstFinding,
    WalkContext,
    is_dict,
    is_list,
    node_line,
    word_literal,
)
from posix_ast_traps import check_exit_trap


def check_call_rules(node: dict[str, object], ctx: WalkContext) -> list[AstFinding]:
    args = node.get("Args")
    unwrapped = _unwrap_call(args) if is_list(args) and args else None
    if unwrapped is None:
        return []
    cmd, rest = unwrapped
    line = node_line(node)
    findings = check_flags(cmd, rest, line)
    extra = _check_specific_builtin(cmd, rest, node, ctx)
    if extra is not None:
        findings.append(extra)
    return findings


def _check_specific_builtin(
    cmd: str,
    rest: list[object],
    node: dict[str, object],
    ctx: WalkContext,
) -> AstFinding | None:
    line = node_line(node)
    if cmd == "cd" and ctx.in_func and not ctx.checked:
        return AstFinding(
            "PSH003",
            line,
            "unchecked 'cd' inside function; check with 'cd ... || return \"$?\"'",
        )
    if cmd == "trap":
        return check_exit_trap(rest, line, ctx.funcs)
    if cmd == "eval":
        return AstFinding(
            "PSH005",
            line,
            "avoid 'eval'; use functions and positional parameters (\"$@\") instead",
        )
    if cmd == "read" and not _has_ifs_assign(node):
        return AstFinding(
            "PSH006",
            line,
            "'read' without 'IFS=' prefix trims whitespace; use 'IFS= read -r ...'",
        )
    if cmd == "." and rest:
        target = word_literal(rest[0])
        if target is not None and "/" not in target:
            return AstFinding(
                "PSH007",
                line,
                f"bare dot-source '. {target}' searches PATH; use '. ./{target}' or an absolute path",
            )
    return None


def _skip_command_flags(args: list[object], index: int) -> int | None:
    while index < len(args):
        flag = word_literal(args[index])
        if flag is None or not flag.startswith("-") or flag == "-":
            return index
        index += 1
        if flag == "--":
            return index
        if "v" in flag[1:] or "V" in flag[1:]:
            return None
    return index


def _step_wrapper(args: list[object], index: int, word: str) -> int | None:
    if word == "command":
        return _skip_command_flags(args, index + 1)
    next_index = index + 1
    if next_index < len(args) and word_literal(args[next_index]) == "--":
        return next_index + 1
    return next_index


def _unwrap_call(args: list[object]) -> tuple[str, list[object]] | None:
    index = 0
    while index < len(args):
        word = word_literal(args[index])
        if word is None:
            return None
        if word in {"command", "exec"}:
            next_index = _step_wrapper(args, index, word)
            if next_index is None:
                return None
            index = next_index
        else:
            return ("." if word == "." else Path(word).name), args[index + 1 :]
    return None


def _has_ifs_assign(call: dict[str, object]) -> bool:
    assigns = call.get("Assigns")
    if not is_list(assigns):
        return False
    for assign in assigns:
        if is_dict(assign):
            name = assign.get("Name")
            if is_dict(name) and name.get("Value") == "IFS":
                return True
    return False
