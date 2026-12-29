"""Check that node parses a script, and run tsc when checkJs is on."""

from __future__ import annotations

import json
import shutil
import sys
from typing import TYPE_CHECKING

from js_support import object_dict, run

if TYPE_CHECKING:
    from pathlib import Path


def node_check(path: Path) -> tuple[int, str]:
    node = shutil.which("node")
    if node is None:
        return 2, "node is not on PATH"
    result = run([node, "--check", str(path)])
    if result.returncode == 0:
        return 0, ""
    return 1, (result.stderr or result.stdout).rstrip()


def node_one(lint_path: Path, origin: Path) -> tuple[list[str], bool]:
    node_status, node_out = node_check(lint_path)
    if node_status == 2:
        print(node_out, file=sys.stderr)
        return [], True
    if node_status == 1:
        return [f"{origin}: node --check: {node_out}"], False
    return [], False


def _checkjs_enabled(root: Path) -> bool:
    return any(
        _sets_checkjs(root / name) for name in ("jsconfig.json", "tsconfig.json")
    )


def _sets_checkjs(config: Path) -> bool:
    if not config.is_file():
        return False
    try:
        parsed: object = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    options = object_dict((object_dict(parsed) or {}).get("compilerOptions"))
    return (options or {}).get("checkJs") is True


def _tsc_bin(root: Path) -> str | None:
    local = root / "node_modules" / ".bin" / "tsc"
    if local.is_file():
        return str(local)
    return shutil.which("tsc")


def run_tsc(root: Path) -> tuple[int, str]:
    if not _checkjs_enabled(root):
        return 0, "note: checkJs is off; skipping tsc"
    tsc = _tsc_bin(root)
    if tsc is None:
        return 0, "note: tsc is not available; skipping optional JSDoc check"
    result = run(
        [tsc, "--allowJs", "--checkJs", "--noEmit", "--pretty", "false"],
        cwd=root,
    )
    if result.returncode == 0:
        return 0, ""
    return 1, (result.stdout or result.stderr).rstrip()
