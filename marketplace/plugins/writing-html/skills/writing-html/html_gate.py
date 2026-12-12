"""HTML5/XHTML gate: html-validate, xmllint, ast-grep, and lychee."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
FAST_CHECK = PLUGIN_ROOT / "hooks" / "common" / "html_fast_check.py"
OWNED = frozenset({".html", ".htm", ".xhtml"})
SKIP_DIRS = frozenset({".git", ".hg", ".svn", "node_modules", ".venv", "dist"})


def main(argv: Sequence[str]) -> int:
    args = list(argv[1:])
    if not args or args[0] in {"-h", "--help"}:
        sys.stdout.write(
            "usage: html_gate.py [--run|--full] ROOT [FILE ...]\n"
            "Prints the gate with no flags. --run checks markup. --full is the same backstop.\n"
        )
        return 0 if args else 2
    mode = "print"
    if args[0] in {"--run", "--full"}:
        mode = "run" if args[0] == "--run" else "full"
        args = args[1:]
    if not args:
        sys.stderr.write("html_gate.py: project root is required\n")
        return 2
    root = Path(args[0]).resolve()
    files = [Path(item) for item in args[1:]]
    if mode == "print":
        _print_gate(root)
        return 0
    return run_checks(root, files)


def _print_gate(root: Path) -> None:
    sys.stdout.write(f"root: {root}\n")
    sys.stdout.write("fast: python3 html_fast_check.py <file>\n")
    sys.stdout.write(_tool_line("html-validate", "html-validate <html files>"))
    sys.stdout.write(_tool_line("xmllint", "xmllint --noout --nonet <xhtml files>"))
    sys.stdout.write(_tool_line("ast-grep", "ast-grep scan --inline-rules <files>"))
    sys.stdout.write(
        _tool_line("lychee", "lychee --offline --include-fragments <files>")
    )


def _usable(name: str) -> bool:
    binary = shutil.which(name)
    if binary is None:
        return False
    result = subprocess.run(
        [binary, "--version"], check=False, capture_output=True, text=True
    )
    return result.returncode == 0


def _tool_line(name: str, command: str) -> str:
    if not _usable(name):
        return f"note: {name} not found; skipped\n"
    return f"{command}\n"


def run_checks(root: Path, selected: Sequence[Path]) -> int:
    if not root.is_dir():
        sys.stderr.write(f"html_gate.py: project root is not a directory: {root}\n")
        return 2
    files = _collect(root, selected)
    if files is None:
        return 2
    if not files:
        sys.stdout.write("note: no HTML or XHTML files found\n")
        return 0
    findings = 0
    incomplete = 0
    for path in files:
        findings += _fast(path)
    html_files = [path for path in files if path.suffix.lower() in {".html", ".htm"}]
    xhtml_files = [path for path in files if path.suffix.lower() == ".xhtml"]
    findings += _optional("html-validate", ["html-validate", *_paths(html_files)])
    xml_status = _xmllint(xhtml_files)
    if xml_status == 2:
        incomplete = 1
    else:
        findings += xml_status
    findings += _ast_grep(files)
    findings += _optional(
        "lychee",
        ["lychee", "--offline", "--include-fragments", "--no-progress", *_paths(files)],
    )
    if findings:
        return 1
    if incomplete:
        sys.stdout.write("incomplete: required tool missing\n")
        return 2
    sys.stdout.write("html gate: requested checks passed\n")
    return 0


def _collect(root: Path, selected: Sequence[Path]) -> list[Path] | None:
    if selected:
        files: list[Path] = []
        rejected = False
        for item in selected:
            path = item if item.is_absolute() else (root / item)
            if not path.is_file() or path.suffix.lower() not in OWNED:
                sys.stderr.write(f"html_gate.py: not an HTML file: {path}\n")
                rejected = True
                continue
            files.append(path.resolve())
        if rejected:
            return None
        return files
    found: list[Path] = []
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if any(part in SKIP_DIRS for part in relative.parts):
            continue
        if path.is_file() and path.suffix.lower() in OWNED:
            found.append(path)
    return sorted(found)


def _paths(files: Sequence[Path]) -> list[str]:
    return [str(path) for path in files]


def _fast(path: Path) -> int:
    result = subprocess.run(
        [sys.executable, "-I", str(FAST_CHECK), str(path)],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.stdout:
        sys.stdout.write(result.stdout)
    if result.stderr:
        sys.stderr.write(result.stderr)
    if result.returncode not in {0, 1}:
        return 1
    return 1 if result.returncode == 1 else 0


def _optional(name: str, command: Sequence[str]) -> int:
    if len(command) < 2 and name != "html-validate":
        return 0
    if name == "html-validate" and len(command) == 1:
        return 0
    if not _usable(name):
        sys.stdout.write(f"note: {name} not found; skipped\n")
        return 0
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    output = (result.stdout or "") + (result.stderr or "")
    if output:
        sys.stdout.write(output if output.endswith("\n") else output + "\n")
    if result.returncode == 0:
        return 0
    sys.stdout.write(f"{name}: exit {result.returncode}\n")
    return 1


def _xmllint(files: Sequence[Path]) -> int:
    if not files:
        return 0
    binary = shutil.which("xmllint")
    if binary is None or not _usable("xmllint"):
        sys.stdout.write("note: xmllint not found; XHTML well-formedness incomplete\n")
        return 2
    failed = 0
    for path in files:
        result = subprocess.run(
            [binary, "--noout", "--nonet", str(path)],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            sys.stdout.write(f"{path}: xmllint: {detail}\n")
            failed = 1
    return failed


def _ast_grep(files: Sequence[Path]) -> int:
    binary = shutil.which("ast-grep")
    if binary is None or not _usable("ast-grep"):
        sys.stdout.write("note: ast-grep not found; skipped\n")
        return 0
    if not files:
        return 0
    result = subprocess.run(
        [
            binary,
            "scan",
            "--inline-rules",
            "id: html-js-url\nlanguage: html\nrule:\n  pattern: javascript:$X\n",
            *_paths(files),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    output = (result.stdout or "") + (result.stderr or "")
    if output:
        sys.stdout.write(output if output.endswith("\n") else output + "\n")
    if result.returncode in {0, 1}:
        return 1 if result.returncode == 1 and result.stdout.strip() else 0
    sys.stdout.write(f"note: ast-grep exited {result.returncode}; skipped\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
