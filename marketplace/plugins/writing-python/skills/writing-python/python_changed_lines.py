"""Find the lines of a Git work tree that changed since a revision."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

_HUNK = re.compile(r"\+(\d+)(?:,(\d+))?")


def changed_lines(root: Path, rev: str) -> set[tuple[Path, int]] | None:
    """Return the changed (file, line) pairs, or None outside a Git work tree."""
    shown = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False)
    if shown.returncode != 0:
        return None
    top = Path(shown.stdout.strip()).resolve()
    known = subprocess.run(["git", "-C", str(top), "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"], capture_output=True, check=False)
    if known.returncode != 0:
        print(f"check_python_ast.py: unknown revision: {rev}", file=sys.stderr)
        raise SystemExit(2)
    diff = subprocess.run(["git", "-C", str(top), "-c", "core.quotepath=off", "diff", "-U0", "--no-color", "--no-ext-diff", rev, "--"], capture_output=True, text=True, check=True)
    return _lines_in_diff(top, diff.stdout) | _untracked_lines(top)


def _lines_in_diff(top: Path, diff: str) -> set[tuple[Path, int]]:
    changed: set[tuple[Path, int]] = set()
    current: Path | None = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            current = _new_path(top, line[4:].rstrip("\t"))
        elif line.startswith("@@") and current is not None:
            changed.update((current, number) for number in _hunk_lines(line))
    return changed


def _new_path(top: Path, name: str) -> Path | None:
    """Resolve a +++ name, which carries a b/ prefix; a deleted file has none."""
    return None if name == "/dev/null" else (top / name[2:]).resolve()


def _hunk_lines(header: str) -> range:
    match = _HUNK.search(header)
    if match is None:
        return range(0)
    first = int(match.group(1))
    return range(first, first + int(match.group(2) or 1))


def _untracked_lines(top: Path) -> set[tuple[Path, int]]:
    listed = subprocess.run(["git", "-C", str(top), "ls-files", "-z", "--others", "--exclude-standard"], capture_output=True, check=True)
    changed: set[tuple[Path, int]] = set()
    for name in listed.stdout.decode("utf-8", errors="surrogateescape").split("\0"):
        path = (top / name).resolve()
        if name.endswith(".py") and path.is_file():
            count = len(path.read_text(encoding="utf-8").splitlines())
            changed.update((path, number) for number in range(1, count + 1))
    return changed
