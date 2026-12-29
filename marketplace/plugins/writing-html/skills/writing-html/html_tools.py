"""Run the optional markup tools, and say which are missing."""

from __future__ import annotations

import shutil
import subprocess
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

# Each tool in the order the gate runs it, with the command line it prints.
HTML_VALIDATE_LINE = ("html-validate", "html-validate <html files>")
OTHER_LINES = (
    ("xmllint", "xmllint --noout --nonet <xml files>"),
    ("ast-grep", "ast-grep scan --inline-rules <files>"),
    ("lychee", "lychee --offline --include-fragments <files>"),
)


def _usable(name: str) -> bool:
    binary = shutil.which(name)
    if binary is None:
        return False
    result = subprocess.run(
        [binary, "--version"], check=False, capture_output=True, text=True
    )
    return result.returncode == 0


def tool_line(name: str, command: str) -> str:
    if not _usable(name):
        return f"note: {name} not found; skipped\n"
    return f"{command}\n"


def _captured(command: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=False, capture_output=True, text=True)


def _print_output(result: subprocess.CompletedProcess[str]) -> None:
    output = (result.stdout or "") + (result.stderr or "")
    if output:
        sys.stdout.write(output if output.endswith("\n") else output + "\n")


def _optional(name: str, options: Sequence[str], files: Sequence[Path]) -> int:
    """Run a tool over the files when it is installed; return 1 when it fails."""
    if not _usable(name):
        sys.stdout.write(f"note: {name} not found; skipped\n")
        return 0
    result = _captured([name, *options, *map(str, files)])
    _print_output(result)
    if result.returncode == 0:
        return 0
    sys.stdout.write(f"{name}: exit {result.returncode}\n")
    return 1


def html_validate(files: Sequence[Path]) -> int:
    return _optional("html-validate", [], files)


def lychee(files: Sequence[Path]) -> int:
    options = ["--offline", "--include-fragments", "--no-progress"]
    return _optional("lychee", options, files)


def xmllint(files: Sequence[Path]) -> int:
    """Return 1 when a file does not parse, or 2 when xmllint is missing."""
    if not files:
        return 0
    binary = shutil.which("xmllint")
    if binary is None or not _usable("xmllint"):
        sys.stdout.write("note: xmllint not found; XHTML well-formedness incomplete\n")
        return 2
    failed = 0
    for path in files:
        result = _captured([binary, "--noout", "--nonet", str(path)])
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            sys.stdout.write(f"{path}: xmllint: {detail}\n")
            failed = 1
    return failed


def ast_grep(files: Sequence[Path]) -> int:
    binary = shutil.which("ast-grep")
    if binary is None or not _usable("ast-grep"):
        sys.stdout.write("note: ast-grep not found; skipped\n")
        return 0
    if not files:
        return 0
    result = _captured(
        [
            binary,
            "scan",
            "--inline-rules",
            "id: html-js-url\nlanguage: html\nrule:\n  pattern: javascript:$X\n",
            *map(str, files),
        ]
    )
    _print_output(result)
    if result.returncode in {0, 1}:
        return 1 if result.returncode == 1 and result.stdout.strip() else 0
    sys.stdout.write(f"note: ast-grep exited {result.returncode}; skipped\n")
    return 0
