# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/shell_gate_common.py.tmpl
# Regenerate with: just hooks
"""Run the shared static tools for one shell file or project.

Each shell plugin supplies its own language policy and behavioral runner.
"""

from __future__ import annotations

import difflib
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from shell_config import ShellConfig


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


def parse_shell(root: Path, absolute: str, dialect: str, text: str) -> tuple[int, str]:
    return command(
        ["shfmt", "-ln", dialect, "--to-json", "--filename", absolute],
        root,
        capture=True,
        data=text,
    )


@dataclass(frozen=True)
class ShellSource:
    """One shell file that shfmt could parse."""

    path: str
    dialect: str
    text: str
    tree: str


def format_file(root: Path, source: ShellSource, config: ShellConfig) -> int:
    # Parser flags disable EditorConfig in shfmt. Its ordinary diff route is
    # safe when auto detection agrees. Explicit dialects use the typed AST so
    # the printer can read the original file's EditorConfig without reparsing.
    if Path(source.path).relative_to(project_root(root)).as_posix() not in dict(
        config.files
    ):
        return command(["shfmt", "-d", "--apply-ignore", "--", source.path], root)[0]
    status, formatted = command(
        ["shfmt", "--from-json", "--filename", source.path, "--apply-ignore"],
        root,
        capture=True,
        data=source.tree,
    )
    if status:
        print(
            f"note: {source.path!r}: typed-JSON formatter support is required for configured {source.dialect}"
        )
        return 2
    # shfmt intentionally emits nothing for EditorConfig ignore=true.
    if formatted and source.text != formatted:
        print(
            "".join(
                difflib.unified_diff(
                    source.text.splitlines(keepends=True),
                    formatted.splitlines(keepends=True),
                    fromfile=source.path,
                    tofile=source.path + " (formatted)",
                )
            ),
            end="",
        )
        return 1
    return 0


def check_style(
    root: Path,
    name: str,
    parsed: tuple[int, ShellSource],
    config: ShellConfig,
    shellcheck: Sequence[str],
) -> int:
    """Report formatting and lint for one file; an unparsed file has no formatting."""
    status, source = parsed
    fmt = status or format_file(root, source, config)
    lint, _ = command(["shellcheck", *shellcheck, "--", source.path], root)
    print(f"format: {name!r}: status {fmt}\nlint: {name!r}: status {lint}")
    return max(fmt, lint)
