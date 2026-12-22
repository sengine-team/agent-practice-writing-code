#!/usr/bin/env python3
"""Deterministic Python AST and diff-scoped suppression checker for writing-python."""

from __future__ import annotations

import argparse
import ast
import io
import re
import subprocess
import sys
import tokenize
from pathlib import Path

_SKIP = frozenset({".git", ".venv", "__pycache__", "node_modules", "dist", "build"})
_IO_EXACT = frozenset({"open", "urllib.request.urlopen", "socket.create_connection"})
_IO_MODS = frozenset({"subprocess", "requests", "httpx"})
_IO_FNS = frozenset({"run", "Popen", "call", "check_call", "check_output", "get", "post", "put", "delete", "patch", "head", "request", "Session", "Client", "AsyncClient"})
_IO_ATTRS = frozenset({"open", "read_text", "read_bytes", "write_text", "write_bytes"})
_O1 = frozenset({"__len__", "__bool__", "__hash__", "__repr__", "__str__"})
_MUTATE = frozenset({"remove", "pop", "append", "extend", "insert", "clear", "discard", "add", "update"})
_DICT_ANY = frozenset({"dict", "Dict", "Mapping", "MutableMapping"})
_PURE = frozenset({"list", "dict", "set", "tuple"})
_BLANKET = re.compile(r"#\s*(?:(?:ruff|flake8):\s*noqa\b|pyright:\s*(?:basic|off\b|[^#]*=\s*(?:false|none)\b))", re.IGNORECASE)
_SCOPED = re.compile(r"#\s*(?:(?:type|pyright):\s*ignore\[[^\]]+\]|noqa:\s*[A-Za-z0-9_,\s-]+)(?P<tail>.*)$", re.IGNORECASE)
_BARE = re.compile(r"#\s*(?:(?:type|pyright):\s*ignore(?!\s*\[)|noqa(?!\s*:\s*[A-Za-z0-9]))", re.IGNORECASE)


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    return (f"{p}.{node.attr}" if (p := _name(node.value)) else node.attr) if isinstance(node, ast.Attribute) else ""


def _is_io(call: ast.Call) -> bool:
    mod, _, attr = (n := _name(call.func)).rpartition(".")
    return n in _IO_EXACT or (mod in _IO_MODS and attr in _IO_FNS) or (isinstance(call.func, ast.Attribute) and call.func.attr in _IO_ATTRS)


def _is_dict_any(node: ast.AST) -> bool:
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Tuple) and len(node.slice.elts) == 2:
        k, v = node.slice.elts
        if _name(node.value).rsplit(".", 1)[-1] in _DICT_ANY and _name(k) == "str" and _name(v).rsplit(".", 1)[-1] == "Any":
            return True
    return any(_is_dict_any(c) for c in ast.iter_child_nodes(node))


def _is_binary(call: ast.Call) -> bool:
    arg = call.args[1] if isinstance(call.func, ast.Name) and call.func.id == "open" and len(call.args) >= 2 else (call.args[0] if isinstance(call.func, ast.Attribute) and call.func.attr == "open" and call.args else None)
    mode = next((kw.value for kw in call.keywords if kw.arg == "mode"), arg)
    return isinstance(mode, ast.Constant) and isinstance(mode.value, str) and "b" in mode.value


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


def _walk_top_io(stmts: list[ast.stmt], hits: list[tuple[int, str]]) -> None:
    for st in stmts:
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(st, ast.If):
            if "TYPE_CHECKING" not in (t := ast.unparse(st.test)) and "__name__" not in t:
                _walk_top_io(st.body + st.orelse, hits)
            continue
        hits.extend((n.lineno, "import-time-io") for n in ast.walk(st) if isinstance(n, ast.Call) and _is_io(n))


def _is_prop_or_o1(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return node.name in _O1 or any(_name(d).rsplit(".", 1)[-1] == "property" for d in node.decorator_list)


def _check_func(node: ast.FunctionDef | ast.AsyncFunctionDef, hits: list[tuple[int, str]]) -> None:
    pos = [a for a in (*node.args.posonlyargs, *node.args.args) if a.arg not in {"self", "cls"}]
    if len(pos) >= 5 or len(node.args.defaults) >= 3:
        hits.append((node.lineno, "high-arity-positional"))
    anns = [a.annotation for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs) if a.annotation] + ([node.returns] if node.returns else [])
    hits.extend((a.lineno, "dict-str-any") for a in anns if _is_dict_any(a))
    if _is_prop_or_o1(node):
        hits.extend((c.lineno, "property-io") for c in ast.walk(node) if isinstance(c, ast.Call) and _is_io(c))


def _is_live_setdefault(node: ast.Call) -> bool:
    return isinstance(node.func, ast.Attribute) and node.func.attr == "setdefault" and len(node.args) == 2 and isinstance(node.args[1], ast.Call) and (_name(node.args[1].func) not in _PURE or bool(node.args[1].args or node.args[1].keywords))


def _is_open_no_encoding(node: ast.Call, fn: str) -> bool:
    is_open = fn == "open" or (isinstance(node.func, ast.Attribute) and node.func.attr in {"open", "read_text", "write_text"})
    return is_open and not any(kw.arg == "encoding" for kw in node.keywords) and not _is_binary(node)


def _check_call(node: ast.Call, hits: list[tuple[int, str]]) -> None:
    fn = _name(node.func)
    if fn in {"suppress", "contextlib.suppress"} and any(_name(a).rsplit(".", 1)[-1] in {"Exception", "BaseException"} for a in node.args):
        hits.append((node.lineno, "broad-contextlib-suppress"))
    if fn == "list" and len(node.args) == 1 and isinstance(node.args[0], ast.Call) and _name(node.args[0].func) in {"groupby", "itertools.groupby"}:
        hits.append((node.lineno, "list-groupby"))
    if _is_live_setdefault(node):
        hits.append((node.lineno, "live-setdefault"))
    if _is_open_no_encoding(node, fn):
        hits.append((node.lineno, "open-missing-encoding"))


def _check_for(node: ast.For, hits: list[tuple[int, str]]) -> None:
    if not isinstance(node.iter, ast.Name):
        return
    tgt = node.iter.id
    for c in ast.walk(node):
        if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and isinstance(c.func.value, ast.Name) and c.func.value.id == tgt and c.func.attr in _MUTATE:
            hits.append((c.lineno, "mutate-while-iterating"))
        elif isinstance(c, ast.Delete):
            hits.extend((c.lineno, "mutate-while-iterating") for e in c.targets if isinstance(e, ast.Subscript) and isinstance(e.value, ast.Name) and e.value.id == tgt)


def _check_file(path: Path, *, only_suppressions: bool) -> list[tuple[int, str]]:
    src = path.read_text(encoding="utf-8")
    hits = _check_suppressions(src)
    if only_suppressions:
        return hits
    tree = ast.parse(src, filename=str(path))
    _walk_top_io(tree.body, hits)
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _check_func(n, hits)
        elif isinstance(n, ast.Call):
            _check_call(n, hits)
        elif isinstance(n, ast.For):
            _check_for(n, hits)
    return hits


def _parse_diff(top: Path, diff_text: str) -> set[tuple[Path, int]]:
    changed: set[tuple[Path, int]] = set()
    cur: Path | None = None
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            cur = None if (raw := line[4:].rstrip("\t")) == "/dev/null" else (top / raw[2:]).resolve()
        elif line.startswith("@@") and cur is not None and (m := re.search(r"\+(\d+)(?:,(\d+))?", line)):
            changed.update((cur, i) for i in range(int(m.group(1)), int(m.group(1)) + (int(m.group(2)) if m.group(2) is not None else 1)))
    return changed


def _changed_lines(root: Path, rev: str) -> set[tuple[Path, int]] | None:
    top_p = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False)
    if top_p.returncode != 0:
        return None
    top = Path(top_p.stdout.strip()).resolve()
    if subprocess.run(["git", "-C", str(top), "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"], capture_output=True, check=False).returncode != 0:
        print(f"check_python_ast.py: unknown revision: {rev}", file=sys.stderr)
        raise SystemExit(2)
    diff = subprocess.run(["git", "-C", str(top), "-c", "core.quotepath=off", "diff", "-U0", "--no-color", "--no-ext-diff", rev, "--"], capture_output=True, text=True, check=True)
    changed = _parse_diff(top, diff.stdout)
    untracked = subprocess.run(["git", "-C", str(top), "ls-files", "-z", "--others", "--exclude-standard"], capture_output=True, check=True)
    for rel in untracked.stdout.decode("utf-8", errors="surrogateescape").split("\0"):
        if rel.endswith(".py") and (p := (top / rel).resolve()).is_file():
            changed.update((p, i) for i in range(1, len(p.read_text(encoding="utf-8").splitlines()) + 1))
    return changed


def _iter_py(paths: list[str]) -> list[Path]:
    return [f for raw in paths for p in (Path(raw),) for f in ([p] if p.is_file() and p.suffix == ".py" else sorted(x for x in p.rglob("*.py") if not (_SKIP & set(x.parts))) if p.is_dir() else [])]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check Python AST and suppression rules.")
    ap.add_argument("--changed-since", dest="rev")
    ap.add_argument("--only-suppressions", action="store_true")
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args(argv)
    files = _iter_py(args.paths)
    anchor = files[0].parent if files else Path(args.paths[0])
    changed = _changed_lines(anchor if anchor.is_dir() else anchor.parent, args.rev) if args.rev else None
    if args.rev and changed is None:
        print("note: not in a git work tree, so --changed-since scans every line", file=sys.stderr)
    findings = sorted(f"{p}:{ln}: {rule}" for p in files for ln, rule in sorted(set(_check_file(p, only_suppressions=args.only_suppressions))) if changed is None or (p.resolve(), ln) in changed)
    if findings:
        print("\n".join(findings))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
