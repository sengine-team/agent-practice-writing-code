"""Call-level POSIX.1-2017 AST checks (flags, cd, trap, eval, read, dot-source).

Pure standard library helpers consumed by posix_ast_rules.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TypeGuard

_NON_PORTABLE_SHORT_FLAGS: dict[str, frozenset[str]] = {
    "sed": frozenset({"i", "r", "z"}),
    "grep": frozenset({"P", "o", "z"}),
    "readlink": frozenset({"f", "e", "m"}),
    "stat": frozenset({"c", "f"}),
    "date": frozenset({"d", "I", "r"}),
    "xargs": frozenset({"0", "r"}),
    "read": frozenset({"d", "a", "n", "N", "p", "s", "t", "u"}),
    "awk": frozenset({"i"}),
}

_FLAGS_WITH_ARG: dict[str, frozenset[str]] = {
    "sed": frozenset({"e", "f"}),
    "grep": frozenset({"e", "f", "m"}),
    "date": frozenset({"d", "f", "r"}),
    "xargs": frozenset({"E", "I", "L", "n", "P", "s"}),
    "awk": frozenset({"F", "f", "v"}),
    "stat": frozenset({"c", "f"}),
    "sort": frozenset({"k", "o", "t", "T"}),
    "cut": frozenset({"b", "c", "d", "f"}),
    "head": frozenset({"c", "n"}),
    "tail": frozenset({"c", "n"}),
}

_FIND_NON_PORTABLE = frozenset(
    {
        "-print0",
        "-maxdepth",
        "-mindepth",
        "-delete",
        "-printf",
        "-iname",
        "-iregex",
        "-regextype",
    }
)
_FIND_EXEC_STOP = frozenset({"-exec", "-execdir", "-ok", "-okdir"})

_LONG_OPT_UTILITIES = frozenset(
    {
        "sed",
        "grep",
        "awk",
        "find",
        "xargs",
        "read",
        "readlink",
        "stat",
        "date",
        "cp",
        "mv",
        "rm",
        "mkdir",
        "chmod",
        "chown",
        "ln",
        "cat",
        "head",
        "tail",
        "sort",
        "uniq",
        "cut",
        "tr",
        "wc",
        "ls",
        "tar",
        "touch",
        "tee",
        "kill",
        "diff",
        "patch",
        "env",
        "printf",
        "mktemp",
    }
)

_INLINE_STATUS_CAPTURE = re.compile(
    r"^\s*[A-Za-z_][A-Za-z0-9_]*=(?:'\$\?'|\"\$\?\"|\$\?|\$\{\?\})(?:\s*[;\n]|$)"
)
_INLINE_EXIT = re.compile(r"(?:[;\n]|&&|\|\|).*\bexit\b", re.DOTALL)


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


def node_uses_param(node: object, param_name: str, *, stop_scopes: bool = False) -> bool:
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


def unwrap_call(args: list[object]) -> tuple[str, list[object]] | None:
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


def _check_find_flags(args: list[object], line: int) -> list[AstFinding]:
    findings: list[AstFinding] = []
    for raw in args:
        arg = word_literal(raw)
        if arg is None:
            continue
        if arg in _FIND_EXEC_STOP:
            break
        if arg in _FIND_NON_PORTABLE or (arg.startswith("--") and len(arg) > 2):
            findings.append(
                AstFinding(
                    "PSH001",
                    line,
                    f"non-portable GNU/BSD flag {arg!r} for 'find'; use POSIX.1-2017 primitives",
                )
            )
    return findings


def _check_short_flag_arg(
    cmd: str, arg: str, line: int
) -> tuple[AstFinding | None, bool]:
    bad_flags = _NON_PORTABLE_SHORT_FLAGS.get(cmd, frozenset())
    arg_flags = _FLAGS_WITH_ARG.get(cmd, frozenset())
    chars = arg[1:]
    for pos, ch in enumerate(chars):
        if ch in bad_flags:
            return (
                AstFinding(
                    "PSH001",
                    line,
                    f"non-portable GNU/BSD flag '-{ch}' for '{cmd}'; use a POSIX.1-2017 alternative",
                ),
                False,
            )
        if ch in arg_flags:
            return None, pos == len(chars) - 1
    return None, False


def _check_one_flag(
    cmd: str, arg: str, line: int
) -> tuple[AstFinding | None, bool]:
    if arg.startswith("--"):
        return (
            AstFinding(
                "PSH001",
                line,
                f"non-portable long option {arg!r} for '{cmd}'; use POSIX.1-2017 short options",
            ),
            False,
        )
    return _check_short_flag_arg(cmd, arg, line)


def check_flags(cmd: str, args: list[object], line: int) -> list[AstFinding]:
    if cmd == "find":
        return _check_find_flags(args, line)
    if cmd not in _LONG_OPT_UTILITIES:
        return []
    findings: list[AstFinding] = []
    skip_next = False
    for raw in args:
        if skip_next:
            skip_next = False
            continue
        arg = word_literal(raw)
        if arg is None or not arg.startswith("-") or arg == "-":
            continue
        if arg == "--":
            break
        finding, skip_next = _check_one_flag(cmd, arg, line)
        if finding is not None:
            findings.append(finding)
    return findings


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
        args = cmd.get("Args") if is_dict(cmd) and cmd.get("Type") == "CallExpr" else None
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


def check_call_rules(node: dict[str, object], ctx: WalkContext) -> list[AstFinding]:
    args = node.get("Args")
    unwrapped = unwrap_call(args) if is_list(args) and args else None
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
            'avoid \'eval\'; use functions and positional parameters ("$@") instead',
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
