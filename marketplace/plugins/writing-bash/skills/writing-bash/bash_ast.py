"""Static AST checks on shfmt --to-json trees for Bash executables."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bash_ast_calls import check_call, located, shell_options
from bash_ast_nodes import command_of, literal, walk
from bash_ast_scopes import (
    condition_ids,
    moved_temporary_files,
    unchecked_cd,
    unguarded_functions,
)
from shell_values import is_object_table

if TYPE_CHECKING:
    from bash_ast_nodes import Node

_PRODUCERS = frozenset({"yes", "seq", "cat", "find"})
_EXISTENCE_TESTS = frozenset({"-e", "-f", "-d", "-r", "-w", "-x", "-L"})
_BASH51_TRANSFORMS = frozenset({"U", "u", "L", "K", "k"})
_ARITHMETIC_CHANGES = frozenset({"++", "--", "=", "+=", "-="})
_SAFE_IN_SUBSTITUTION = frozenset({None, "return", "exit", ":", "trap"})


def check_bash_ast(
    tree: object, min_version: tuple[int, int, int] = (5, 2, 0)
) -> list[str]:
    """Return deterministic AST findings from a parsed shfmt JSON tree."""
    if not is_object_table(tree):
        return []
    nodes = list(walk(tree))
    tested, options = condition_ids(nodes), shell_options(nodes)
    findings: list[str] = []
    for node in nodes:
        message = _check_node(node, id(node) in tested, options)
        if message is None and min_version < (5, 1, 0):
            message = _check_transform(node)
        if message is not None:
            findings.append(located(node, message))
    findings.extend(unchecked_cd(nodes, tested))
    findings.extend(unguarded_functions(nodes, tested))
    findings.extend(moved_temporary_files(nodes))
    return findings


def _check_node(node: Node, tested: bool, options: set[str]) -> str | None:
    match node.get("Type"):
        case "CallExpr":
            return check_call(node)
        case "ArithmCmd" if not tested:
            return _check_arithmetic(node)
        case "BinaryCmd" if not tested and node.get("Op") == "|":
            return _check_pipeline(node)
        case "ForClause" if not options & {"nullglob", "failglob"}:
            return _check_glob_loop(node)
        case "CmdSubst" if "inherit_errexit" not in options:
            return _check_substitution(node)
        case _:
            return None


def _check_arithmetic(node: Node) -> str | None:
    if node.get("X", {}).get("Op") not in _ARITHMETIC_CHANGES:
        return None
    return "'((...))' exits nonzero on 0 under set -e; use x=$((...))"


def _check_pipeline(node: Node) -> str | None:
    producer, consumer = (
        command_of(node.get(side, {}).get("Cmd", {}))[0] for side in ("X", "Y")
    )
    if producer not in _PRODUCERS or consumer != "head":
        return None
    return "pipeline into head triggers SIGPIPE under pipefail"


def _check_glob_loop(node: Node) -> str | None:
    items = node.get("Loop", {}).get("Items", ())
    parts = [part for item in items for part in item.get("Parts", ())]
    guarded = any(
        found.get("Type") == "UnaryTest" and found.get("Op") in _EXISTENCE_TESTS
        for found in walk(node.get("Do"))
    )
    if guarded or not any(_is_glob(part) for part in parts):
        return None
    return "glob loop without nullglob/failglob or existence guard"


def _is_glob(part: dict[str, Any]) -> bool:
    return part.get("Type") == "Lit" and not set("*?[").isdisjoint(
        part.get("Value", "")
    )


def _check_substitution(node: Node) -> str | None:
    earlier = [statement.get("Cmd", {}) for statement in node.get("Stmts", ())[:-1]]
    if not any(
        command.get("Type") == "CallExpr"
        and command_of(command)[0] not in _SAFE_IN_SUBSTITUTION
        for command in earlier
    ):
        return None
    return "multi-statement command substitution masks earlier failures"


def _check_transform(node: Node) -> str | None:
    change: Node = node.get("Exp", {}) if node.get("Type") == "ParamExp" else {}
    transform = literal(change.get("Word")) if change.get("Op") == "@" else None
    if transform not in _BASH51_TRANSFORMS:
        return None
    return f"parameter transform '@{transform}' requires Bash 5.1+"
