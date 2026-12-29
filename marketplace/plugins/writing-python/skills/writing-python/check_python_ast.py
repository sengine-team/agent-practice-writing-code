#!/usr/bin/env python3
"""Deterministic Python AST and diff-scoped suppression checker for writing-python."""

from __future__ import annotations

import argparse
import ast
import io
import re
import sys
import tokenize
from pathlib import Path

# The gate runs this file with python3 -I, which leaves its folder off sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from python_ast_blocks import function_findings, import_time_findings, loop_findings
from python_ast_calls import call_rules
from python_changed_lines import changed_lines

_SKIP = frozenset({".git", ".venv", "__pycache__", "node_modules", "dist", "build"})
_BLANKET = re.compile(r"#\s*(?:(?:ruff|flake8):\s*noqa\b|pyright:\s*(?:basic|off\b|[^#]*=\s*(?:false|none)\b))", re.IGNORECASE)
_SCOPED = re.compile(r"#\s*(?:(?:type|pyright):\s*ignore\[[^\]]+\]|noqa:\s*[A-Za-z0-9_,\s-]+)(?P<tail>.*)$", re.IGNORECASE)
_BARE = re.compile(r"#\s*(?:(?:type|pyright):\s*ignore(?!\s*\[)|noqa(?!\s*:\s*[A-Za-z0-9]))", re.IGNORECASE)


def _check_suppressions(source: str) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type != tokenize.COMMENT:
            continue
        ln, txt = tok.start[0], tok.string
        if _BLANKET.search(txt):
            hits.append((ln, "file-blanket-suppression"))
        elif _BARE.search(txt):
            hits.append((ln, "bare-suppression"))
        elif (m := _SCOPED.search(txt)) and not re.search(r"#\s*\S", m.group("tail")):
            hits.append((ln, "suppression-no-reason"))
    return hits


def _check_file(path: Path, *, only_suppressions: bool) -> set[tuple[int, str]]:
    source = path.read_text(encoding="utf-8")
    hits = set(_check_suppressions(source))
    if only_suppressions:
        return hits
    tree = ast.parse(source, filename=str(path))
    hits.update(import_time_findings(tree.body))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            hits.update(function_findings(node))
        elif isinstance(node, ast.Call):
            hits.update((node.lineno, rule) for rule in call_rules(node))
        elif isinstance(node, ast.For):
            hits.update(loop_findings(node))
    return hits


def _python_files(raw: str) -> list[Path]:
    path = Path(raw)
    if path.is_file():
        return [path] if path.suffix == ".py" else []
    return sorted(found for found in path.rglob("*.py") if not _SKIP & set(found.parts))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check Python AST and suppression rules.")
    ap.add_argument("--changed-since", dest="rev")
    ap.add_argument("--only-suppressions", action="store_true")
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args(argv)
    files = [path for raw in args.paths for path in _python_files(raw)]
    changed: set[tuple[Path, int]] | None = None
    if args.rev:
        anchor = files[0].parent if files else Path(args.paths[0])
        changed = changed_lines(anchor if anchor.is_dir() else anchor.parent, args.rev)
        if changed is None:
            print("note: not in a git work tree, so --changed-since scans every line", file=sys.stderr)
    findings = sorted(
        f"{path}:{line}: {rule}"
        for path in files
        for line, rule in _check_file(path, only_suppressions=args.only_suppressions)
        if changed is None or (path.resolve(), line) in changed
    )
    if findings:
        print("\n".join(findings))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
