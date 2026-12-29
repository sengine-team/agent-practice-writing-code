# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/shell_library.py.tmpl
# Regenerate with: just hooks
"""Decide whether sourcing a shell library changes its caller's options."""

from __future__ import annotations

from shell_values import is_object_list, is_object_table, literal_word

_DORMANT = frozenset({"FuncDecl", "Subshell", "CmdSubst", "ProcSubst"})
_WRAPPERS = frozenset({"command", "builtin"})


def library_tree_policy(tree: object, functions: frozenset[str] = frozenset()) -> int:
    """Reject source-time option changes, including compound commands.

    Function bodies are dormant at definition time. Dynamic code and calls to
    locally defined functions need review rather than a guessed success.
    """
    if is_object_list(tree):
        return max((library_tree_policy(child, functions) for child in tree), default=0)
    if not is_object_table(tree) or tree.get("Type") in _DORMANT:
        return 0
    # Still inspect assignments/redirections around a call. They may contain
    # source-time compound commands of their own.
    children = library_tree_policy(list(tree.values()), functions)
    return max(_call_policy(tree, functions), children)


def _call_policy(node: dict[str, object], functions: frozenset[str]) -> int:
    args = node.get("Args") if node.get("Type") == "CallExpr" else None
    if not is_object_list(args) or not args:
        return 0
    words = [literal_word(arg) for arg in args]
    name = words[0]
    if name is None or name in {"eval", "source", "."} or name in functions:
        return 2
    if name in {"set", "shopt"} or name in _WRAPPERS:
        literal = [word for word in words if word is not None]
        return _option_call_policy(literal) if len(literal) == len(words) else 2
    return 0


def _option_call_policy(words: list[str]) -> int:
    """Resolve literal option queries and a bounded builtin-wrapper grammar."""
    while words and words[0] in _WRAPPERS:
        wrapper, *words = words
        if wrapper == "command":
            flags, words = _split_flags(words)
            if not flags.issubset("pVv"):
                return 2
            if flags.intersection("vV"):
                return 0
        elif words[:1] == ["--"]:
            words = words[1:]
    if words[:1] == ["set"]:
        return 0 if words[1:] in ([], ["-o"], ["+o"]) else 1
    return _shopt_policy(words[1:]) if words[:1] == ["shopt"] else 2


def _shopt_policy(args: list[str]) -> int:
    flags, names = _split_flags(args)
    if not flags.issubset("pqsuo"):
        return 2
    # -p/-q do not cancel -s/-u: shopt -sq nullglob still enables it.
    return 1 if names and flags.intersection("su") else 0


def _split_flags(words: list[str]) -> tuple[set[str], list[str]]:
    """Return the option letters before the operands; a lone dash counts as one."""
    flags: set[str] = set()
    while words and words[0].startswith("-"):
        flag, *words = words
        if flag == "--":
            break
        flags.update(flag[1:] or "-")
    return flags, words
