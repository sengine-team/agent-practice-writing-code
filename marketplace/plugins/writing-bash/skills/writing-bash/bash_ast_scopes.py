"""Rules that need the whole tree: functions, conditions and temporary files."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bash_ast_calls import located
from bash_ast_nodes import calls, command_of, line_of, walk

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from bash_ast_nodes import Node

_BRANCHES = frozenset({"IfClause", "WhileClause", "CaseClause"})


def condition_ids(nodes: Sequence[Node]) -> set[int]:
    """Identify every node whose status a condition already tests."""
    return {
        id(found) for node in nodes for part in _tested(node) for found in walk(part)
    }


def _tested(node: Node) -> Iterator[object]:
    kind = node.get("Type")
    if kind in {"IfClause", "WhileClause"}:
        yield node.get("Cond")
    elif kind == "BinaryCmd" and node.get("Op") in {"&&", "||"}:
        yield node.get("X")
    if node.get("Negated"):
        yield node.get("Cmd")


def unchecked_cd(nodes: Sequence[Node], tested: set[int]) -> Iterator[str]:
    for node in nodes:
        if node.get("Type") not in {"FuncDecl", "CmdSubst"}:
            continue
        for call in calls(node):
            if command_of(call)[0] == "cd" and id(call) not in tested:
                yield located(
                    call,
                    "unchecked cd inside function/subshell; use cd ... || return",
                )


def unguarded_functions(nodes: Sequence[Node], tested: set[int]) -> Iterator[str]:
    """Find functions called in a condition, where set -e does nothing."""
    functions: dict[str, Node] = {
        node["Name"]["Value"]: node
        for node in nodes
        if node.get("Type") == "FuncDecl" and node.get("Name", {}).get("Value")
    }
    called = {
        command_of(node)[0]
        for node in nodes
        if node.get("Type") == "CallExpr" and id(node) in tested
    }
    for name in sorted(functions.keys() & called):
        body = functions[name].get("Body", {}).get("Cmd", {}).get("Stmts", ())
        if len(body) >= 2 and not any(_controls_flow(found) for found in walk(body)):
            yield located(
                functions[name],
                f"conditional function '{name}' lacks explicit failure checks",
            )


def _controls_flow(node: Node) -> bool:
    kind = node.get("Type")
    if kind == "BinaryCmd":
        return node.get("Op") in {"&&", "||"}
    if kind == "CallExpr":
        return command_of(node)[0] in {"return", "exit"}
    return kind in _BRANCHES


def moved_temporary_files(nodes: Sequence[Node]) -> Iterator[str]:
    """Find mktemp files moved into place with their private 0600 mode."""
    made: set[str] = set()
    changed: set[str] = set()
    moved: list[tuple[str, int]] = []
    for call in nodes:
        if call.get("Type") != "CallExpr":
            continue
        made.update(_mktemp_names(call))
        name, operands = command_of(call)
        if name == "chmod":
            changed.update(_variables(operands))
        elif name == "mv":
            moved.extend((variable, line_of(call)) for variable in _variables(operands))
    for variable, line in moved:
        if variable in made - changed:
            yield f"line {line}: mktemp file '${variable}' moved without explicit chmod (0600)"


def _mktemp_names(call: Node) -> Iterator[str]:
    for assign in call.get("Assigns", ()):
        if any(
            command_of(found)[0] == "mktemp" for found in calls(assign.get("Value"))
        ):
            yield assign.get("Name", {}).get("Value", "")


def _variables(node: object) -> set[str]:
    return {
        found["Param"]["Value"]
        for found in walk(node)
        if found.get("Type") == "ParamExp" and isinstance(found.get("Param"), dict)
    }
