"""Static AST checks on shfmt --to-json trees for Bash executables."""

from __future__ import annotations

import re
from typing import Any

_EXIT_RE = re.compile(r"(?:^|[;&|(\s])exit\s+[0-9]+\b")
_PATH_CMDS = frozenset({"cp", "mv", "rm", "ln", "cat"})
_PRODUCERS = frozenset({"yes", "seq", "cat", "find"})
_EXIST_TESTS = frozenset({"-e", "-f", "-d", "-r", "-w", "-x", "-L"})
_BASH51_OPS = frozenset({"U", "u", "L", "K", "k"})
_ARITH_OPS = frozenset({"++", "--", "=", "+=", "-="})
_EXPANDS = frozenset({"ParamExp", "CmdSubst", "ArithmExp", "ProcSubst"})
_SAFE_SUB = frozenset({"return", "exit", ":", "trap"})


def _walk(node: Any):
    if isinstance(node, dict):
        yield node
        for child in node.values():
            yield from _walk(child)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


def _lit(word: Any) -> str | None:
    if not isinstance(word, dict):
        return None
    if word.get("Type") in {"Lit", "SglQuoted"}:
        return str(word.get("Value", ""))
    chunks = [_lit(p) for p in word.get("Parts", ())]
    return "".join(chunks) if chunks and all(c is not None for c in chunks) else None


def _line(node: Any) -> int:
    return next((n["Pos"]["Line"] for n in _walk(node) if isinstance(n.get("Pos"), dict) and isinstance(n["Pos"].get("Line"), int)), 0)


def _call(cmd: dict[str, Any]) -> tuple[str | None, list[Any]]:
    args = cmd.get("Args") or []
    idx = 0
    while idx < len(args) and _lit(args[idx]) in {"builtin", "command"}:
        idx += 1
        while idx < len(args) and (_lit(args[idx]) or "").startswith("-"):
            stop = _lit(args[idx]) == "--"
            idx += 1
            if stop:
                break
    return (_lit(args[idx]), args[idx + 1 :]) if idx < len(args) else (None, [])


def _refs(node: Any) -> set[str]:
    return {n["Param"]["Value"] for n in _walk(node) if n.get("Type") == "ParamExp" and isinstance(n.get("Param"), dict)}


def _cond_ids(nodes: list[dict[str, Any]]) -> set[int]:
    ids: set[int] = set()
    for n in nodes:
        kind = n.get("Type")
        if kind in {"IfClause", "WhileClause"}:
            ids.update(id(c) for c in _walk(n.get("Cond")))
        elif kind == "BinaryCmd" and n.get("Op") in {"&&", "||"}:
            ids.update(id(c) for c in _walk(n.get("X")))
        if n.get("Negated"):
            ids.update(id(c) for c in _walk(n.get("Cmd")))
    return ids


def _rule_call(n: dict[str, Any], out: list[str]) -> None:
    name, rest = _call(n)
    ln = _line(n)
    if name == "eval" and any(x.get("Type") in _EXPANDS for x in _walk(rest)):
        out.append(f"line {ln}: dynamic eval enables injection; use an argument array")
    elif name == "trap" and len(rest) >= 2:
        handler = _lit(rest[0])
        if {_lit(a) for a in rest[1:]} & {"EXIT", "0"} and handler and _EXIT_RE.search(handler):
            out.append(f"line {ln}: EXIT trap hardcodes exit status and masks failures")
        elif any(x.get("Type") in _EXPANDS for x in _walk(rest[0])):
            out.append(f"line {ln}: trap handler expands at registration; single-quote it")
    elif name == "sed" or name in _PATH_CMDS:
        _rule_args(name, ln, rest, out)


def _rule_args(name: str, ln: int, rest: list[Any], out: list[str]) -> None:
    for arg in rest:
        tok = _lit(arg)
        if tok == "--":
            return
        if name == "sed" and tok and tok.startswith(("-i", "--in-place")):
            out.append(f"line {ln}: sed -i is non-portable (GNU vs BSD); stage via mktemp")
            return
        if name in _PATH_CMDS and not (tok and tok.startswith("-")):
            first = (arg.get("Parts") or [{}])[0]
            first = (first.get("Parts") or [{}])[0] if first.get("Type") == "DblQuoted" else first
            if first.get("Type") == "ParamExp":
                out.append(f"line {ln}: {name} variable path without '--'; pass '--' before paths")
                return


def _rule_for(n: dict[str, Any], shopts: set[str], out: list[str]) -> None:
    if shopts & {"nullglob", "failglob"}:
        return
    parts = [p for it in n.get("Loop", {}).get("Items", ()) for p in it.get("Parts", ())]
    has_glob = any(p.get("Type") == "Lit" and any(c in p.get("Value", "") for c in "*?[") for p in parts)
    guarded = any(x.get("Type") == "UnaryTest" and x.get("Op") in _EXIST_TESTS for x in _walk(n.get("Do")))
    if has_glob and not guarded:
        out.append(f"line {_line(n)}: glob loop without nullglob/failglob or existence guard")


def _rule_sub(n: dict[str, Any], shopts: set[str], out: list[str]) -> None:
    sub = n.get("Stmts", ())
    if "inherit_errexit" in shopts or len(sub) < 2:
        return
    if any(s.get("Cmd", {}).get("Type") == "CallExpr" and _call(s["Cmd"])[0] not in {None, *_SAFE_SUB} for s in sub[:-1]):
        out.append(f"line {_line(n)}: multi-statement command substitution masks earlier failures")


def _has_ctrl(body: list[Any]) -> bool:
    return any(x.get("Type") in {"IfClause", "WhileClause", "CaseClause"} or (x.get("Type") == "BinaryCmd" and x.get("Op") in {"&&", "||"}) or (x.get("Type") == "CallExpr" and _call(x)[0] in {"return", "exit"}) for x in _walk(body))


def _rule_scoped(nodes: list[dict[str, Any]], cond: set[int], out: list[str]) -> None:
    funcs: dict[str, tuple[int, list[Any]]] = {}
    for n in nodes:
        kind = n.get("Type")
        if kind in {"FuncDecl", "CmdSubst"}:
            out.extend(f"line {_line(c)}: unchecked cd inside function/subshell; use cd ... || return" for c in _walk(n) if c.get("Type") == "CallExpr" and _call(c)[0] == "cd" and id(c) not in cond)
        if kind == "FuncDecl" and n.get("Name", {}).get("Value"):
            funcs[n["Name"]["Value"]] = (_line(n), n.get("Body", {}).get("Cmd", {}).get("Stmts", ()))
    cond_calls = {_call(n)[0] for n in nodes if n.get("Type") == "CallExpr" and id(n) in cond}
    for name in sorted(cond_calls & funcs.keys()):
        ln, body = funcs[name]
        if len(body) >= 2 and not _has_ctrl(body):
            out.append(f"line {ln}: conditional function '{name}' lacks explicit failure checks")


def _rule_mktemp(nodes: list[dict[str, Any]], out: list[str]) -> None:
    mktemp_vars, chmod_vars, mv_refs = set(), set(), []
    for n in nodes:
        if n.get("Type") != "CallExpr":
            continue
        mktemp_vars.update(a.get("Name", {}).get("Value", "") for a in n.get("Assigns", ()) if any(c.get("Type") == "CallExpr" and _call(c)[0] == "mktemp" for c in _walk(a.get("Value"))))
        name, rest = _call(n)
        if name == "chmod":
            chmod_vars.update(_refs(rest))
        elif name == "mv":
            mv_refs.extend((ref, _line(n)) for ref in _refs(rest))
    out.extend(f"line {ln}: mktemp file '${v}' moved without explicit chmod (0600)" for v, ln in mv_refs if v in mktemp_vars and v not in chmod_vars)


def _shopts(nodes: list[dict[str, Any]]) -> set[str]:
    enabled: set[str] = set()
    for n in nodes:
        if n.get("Type") != "CallExpr" or _call(n)[0] != "shopt":
            continue
        lits = [_lit(a) or "" for a in _call(n)[1]]
        if any(t.startswith("-") and "s" in t[1:] for t in lits):
            enabled.update(t for t in lits if t and not t.startswith("-"))
    return enabled


def _rule_node(n: dict[str, Any], cond: set[int], shopts: set[str], out: list[str]) -> None:
    kind = n.get("Type")
    if kind == "CallExpr":
        _rule_call(n, out)
    elif kind == "ArithmCmd" and id(n) not in cond and n.get("X", {}).get("Op") in _ARITH_OPS:
        out.append(f"line {_line(n)}: '((...))' exits nonzero on 0 under set -e; use x=$((...))")
    elif kind == "BinaryCmd" and n.get("Op") == "|" and id(n) not in cond:
        if _call(n.get("X", {}).get("Cmd", {}))[0] in _PRODUCERS and _call(n.get("Y", {}).get("Cmd", {}))[0] == "head":
            out.append(f"line {_line(n)}: pipeline into head triggers SIGPIPE under pipefail")
    elif kind == "ForClause":
        _rule_for(n, shopts, out)
    elif kind == "CmdSubst":
        _rule_sub(n, shopts, out)


def _check_bash_ast(tree: Any, min_version: tuple[int, int, int] = (5, 2, 0)) -> list[str]:
    """Return deterministic AST findings from a parsed shfmt JSON tree."""
    if not isinstance(tree, dict):
        return []
    nodes = list(_walk(tree))
    out: list[str] = []
    cond, shopts = _cond_ids(nodes), _shopts(nodes)
    for n in nodes:
        _rule_node(n, cond, shopts, out)
        if min_version < (5, 1, 0) and n.get("Type") == "ParamExp" and n.get("Exp", {}).get("Op") == "@":
            op = _lit(n["Exp"].get("Word"))
            if op in _BASH51_OPS:
                out.append(f"line {_line(n)}: parameter transform '@{op}' requires Bash 5.1+")
    _rule_scoped(nodes, cond, out)
    _rule_mktemp(nodes, out)
    return out
