"""Find options that POSIX.1-2017 utilities do not have."""

from __future__ import annotations

from posix_ast_nodes import AstFinding, word_literal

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


def _check_one_flag(cmd: str, arg: str, line: int) -> tuple[AstFinding | None, bool]:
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
