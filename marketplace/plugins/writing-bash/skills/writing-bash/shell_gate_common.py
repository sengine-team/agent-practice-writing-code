# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/shell_gate_common.py.tmpl
# Regenerate with: just hooks
"""Shared literal-header, static-tool and shell AST mechanics.

Each shell plugin supplies its own language policy and behavioral runner.
"""

from __future__ import annotations

import difflib
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TypeGuard

if TYPE_CHECKING:
    from collections.abc import Sequence

    from shell_support import ShellConfig


@dataclass(frozen=True)
class PolicyResult:
    """A policy finding, successful check, or unsupported header."""

    status: int
    message: str


def _set_options(words: list[str], enabled: set[str]) -> bool:
    """Apply a literal, deliberately small subset of the shell's set grammar."""
    index = 1
    while index < len(words):
        word = words[index]
        if not word.startswith(("-", "+")) or len(word) < 2:
            return False
        enable = word[0] == "-"
        for option in word[1:]:
            if option == "o":
                index += 1
                if index >= len(words):
                    return False
                name = {"errexit": "e", "nounset": "u", "pipefail": "pipefail"}.get(
                    words[index]
                )
                if name is None:
                    return False
            elif option in {"e", "u"}:
                name = option
            else:
                return False
            if enable:
                enabled.add(name)
            else:
                enabled.discard(name)
        index += 1
    return len(words) > 1


def _without_header_comment(line: str) -> str:
    """Remove only an unquoted comment that starts at a shell word boundary."""
    quote = ""
    escaped = False
    for index, character in enumerate(line):
        if escaped:
            escaped = False
            continue
        if character == "\\" and quote != "'":
            escaped = True
            continue
        if quote:
            if character == quote:
                quote = ""
            continue
        if character in {"'", '"'}:
            quote = character
        elif character == "#" and (
            index == 0 or line[index - 1].isspace() or line[index - 1] in ";|&()"
        ):
            return line[:index].rstrip()
    return line


def header_policy(
    text: str,
    path: str,
    *,
    required: frozenset[str],
    reason: str | None,
    libraries: tuple[str, ...],
    shebang: re.Pattern[str],
    label: str,
) -> PolicyResult:
    """Check the supported literal strict-header grammar, without execution."""
    description = f"{path!r}: required options {sorted(required)}"
    if reason is not None:
        description += f"; reason: {reason}"
    if path in libraries:
        # Libraries are conservative: dynamic option manipulation cannot be
        # certified by this small parser. Function-only libraries are accepted.
        if re.search(r"(?:^|[;\n])\s*(?:set\s+[-+]|shopt\b)", text):
            return PolicyResult(1, f"{path!r}: library changes caller options")
        if re.search(r"\b(?:eval|source)\b|(?:^|[;\n])\s*\.\s", text):
            return PolicyResult(
                2, f"{path!r}: library option preservation needs review"
            )
        return PolicyResult(0, f"{path!r}: library preserves caller options")
    if not shebang.match(text.split("\n", 1)[0]):
        return PolicyResult(1, description + f"; missing {label} shebang")
    enabled: set[str] = set()
    for raw in text.splitlines()[1:]:
        line = _without_header_comment(raw.strip())
        if not line or line.startswith("#"):
            continue
        # Quotes, expansions, continuations and compound statements in a set
        # header are not interpreted. shlex alone would erase those distinctions.
        if re.match(r"set(?:\s|$)", line):
            if re.search(r"[\\$`'\"(){}&|<>]", line):
                return PolicyResult(2, description + "; unsupported set header syntax")
            for segment in line.split(";"):
                words = shlex.split(segment, comments=False)
                if not words:
                    continue
                if words[0] != "set" or not _set_options(words, enabled):
                    return PolicyResult(
                        2, description + "; unsupported set header syntax"
                    )
            continue
        break
    missing = required.difference(enabled)
    if missing:
        return PolicyResult(
            1, description + f"; missing {sorted(missing)} before operational code"
        )
    return PolicyResult(0, description)


def command(
    argv: Sequence[str], root: Path, *, capture: bool = False, data: str | None = None
) -> tuple[int, str]:
    if shutil.which(argv[0]) is None:
        print(f"note: missing required command {argv[0]}")
        return 2, ""
    try:
        result = subprocess.run(
            list(argv),
            cwd=root,
            input=data,
            text=True,
            capture_output=capture,
            check=False,
        )
    except OSError as error:
        print(f"note: cannot run {argv[0]}: {error}")
        return 2, ""
    if capture and result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    status = (
        0 if result.returncode == 0 else 2 if result.returncode in {126, 127} else 1
    )
    return status, result.stdout if capture else ""


def checked_root(path: str) -> Path:
    root = Path(path).resolve()
    if not root.is_dir():
        raise ValueError(f"root is not a directory: {path!r}")
    return root


def project_root(root: Path) -> Path:
    if shutil.which("git") is None:
        return root
    result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--show-toplevel"],
        capture_output=True,
        check=False,
    )
    return (
        Path(os.fsdecode(result.stdout).strip()).resolve()
        if result.returncode == 0
        else root
    )


def _object_table(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def _object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _literal_word(word: object) -> str | None:
    if not _object_table(word):
        return None
    value = word.get("Value")
    if word.get("Type") in {"Lit", "SglQuoted"} and isinstance(value, str):
        return value
    parts = word.get("Parts")
    if not _object_list(parts):
        return None
    fragments = [_literal_word(part) for part in parts]
    return (
        "".join(fragment for fragment in fragments if fragment is not None)
        if all(fragment is not None for fragment in fragments)
        else None
    )


def function_names(tree: object) -> frozenset[str]:
    if _object_list(tree):
        return frozenset[str]().union(*(function_names(child) for child in tree))
    if not _object_table(tree):
        return frozenset()
    name = tree.get("Name")
    if tree.get("Type") == "FuncDecl" and _object_table(name):
        value = name.get("Value")
        return frozenset({value}) if isinstance(value, str) else frozenset()
    return frozenset[str]().union(*(function_names(child) for child in tree.values()))


def _option_call_policy(words: list[str | None]) -> int:
    """Resolve literal option queries and a bounded builtin-wrapper grammar."""
    if any(word is None for word in words):
        return 2
    literal = [word for word in words if word is not None]
    while literal and literal[0] in {"command", "builtin"}:
        wrapper, *literal = literal
        if wrapper == "command":
            query = False
            while literal and literal[0].startswith("-"):
                flag, *literal = literal
                if flag == "--":
                    break
                if len(flag) < 2 or set(flag[1:]).difference("pVv"):
                    return 2
                query = query or "v" in flag or "V" in flag
            if query:
                return 0
        elif literal and literal[0] == "--":
            literal = literal[1:]
    if not literal:
        return 2
    name, *args = literal
    if name == "set":
        return 0 if args in ([], ["-o"], ["+o"]) else 1
    if name != "shopt":
        return 2
    flags: set[str] = set()
    while args and args[0].startswith("-"):
        flag, *args = args
        if flag == "--":
            break
        if len(flag) < 2 or set(flag[1:]).difference("pqsuo"):
            return 2
        flags.update(flag[1:])
    # -p/-q do not cancel -s/-u: shopt -sq nullglob still enables it.
    return 1 if args and flags.intersection({"s", "u"}) else 0


def library_tree_policy(tree: object, functions: frozenset[str] = frozenset()) -> int:
    """Reject source-time option changes, including compound commands.

    Function bodies are dormant at definition time. Dynamic code and calls to
    locally defined functions need review rather than a guessed success.
    """
    if _object_list(tree):
        return max((library_tree_policy(child, functions) for child in tree), default=0)
    if not _object_table(tree):
        return 0
    if tree.get("Type") in {"FuncDecl", "Subshell", "CmdSubst", "ProcSubst"}:
        return 0
    if tree.get("Type") == "CallExpr":
        args = tree.get("Args")
        if _object_list(args) and args:
            words = [_literal_word(arg) for arg in args]
            name = words[0]
            if name is None or name in {"eval", "source", "."} or name in functions:
                return 2
            if name in {"set", "shopt", "command", "builtin"}:
                # Still inspect assignments/redirections around a query. They
                # may contain source-time compound commands of their own.
                status = _option_call_policy(words)
                return max(
                    status,
                    max(
                        (
                            library_tree_policy(child, functions)
                            for child in tree.values()
                        ),
                        default=0,
                    ),
                )
    return max(
        (library_tree_policy(child, functions) for child in tree.values()), default=0
    )


def parse_shell(root: Path, absolute: str, dialect: str, text: str) -> tuple[int, str]:
    return command(
        ["shfmt", "-ln", dialect, "--to-json", "--filename", absolute],
        root,
        capture=True,
        data=text,
    )


def format_file(
    root: Path, path: str, dialect: str, text: str, tree: str, config: ShellConfig
) -> int:
    # Parser flags disable EditorConfig in shfmt. Its ordinary diff route is
    # safe when auto detection agrees. Explicit dialects use the typed AST so
    # the printer can read the original file's EditorConfig without reparsing.
    if Path(path).relative_to(project_root(root)).as_posix() not in dict(config.files):
        return command(["shfmt", "-d", "--apply-ignore", "--", path], root)[0]
    status, formatted = command(
        ["shfmt", "--from-json", "--filename", path, "--apply-ignore"],
        root,
        capture=True,
        data=tree,
    )
    if status:
        print(
            f"note: {path!r}: typed-JSON formatter support is required for configured {dialect}"
        )
        return 2
    # shfmt intentionally emits nothing for EditorConfig ignore=true.
    if formatted and text != formatted:
        print(
            "".join(
                difflib.unified_diff(
                    text.splitlines(keepends=True),
                    formatted.splitlines(keepends=True),
                    fromfile=path,
                    tofile=path + " (formatted)",
                )
            ),
            end="",
        )
        return 1
    return 0
