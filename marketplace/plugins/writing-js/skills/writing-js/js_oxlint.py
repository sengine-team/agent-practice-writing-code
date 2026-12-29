"""Run oxlint with the skill's rules and read its diagnostics."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from js_support import is_object_list, object_dict, run

_OXLINT_CONFIG = Path(__file__).resolve().parent / "oxlintrc.json"


def _mise_oxlint_bins() -> list[Path]:
    root = Path.home() / ".local/share/mise/installs/npm-oxlint"
    if not root.is_dir():
        return []
    found: list[Path] = []
    for install in sorted(root.iterdir(), reverse=True):
        candidate = install / "node_modules" / ".bin" / "oxlint"
        if candidate.is_file():
            found.append(candidate)
    return found


def oxlint_candidates() -> list[str]:
    """Return each distinct oxlint that can run: the override, PATH, then mise."""
    candidates = [os.environ.get("WRITING_JS_OXLINT") or ""]
    found = shutil.which("oxlint")
    if found and "/mise/shims/" not in found:
        candidates.append(found)
    candidates.extend(str(path) for path in _mise_oxlint_bins())
    unique: dict[Path, str] = {}
    for candidate in filter(None, candidates):
        path = Path(candidate)
        if path.is_file() and os.access(path, os.X_OK):
            unique.setdefault(path.resolve(), str(path))
    return list(unique.values())


def _errors(output: str) -> list[dict[str, object]]:
    """Return the error diagnostics in oxlint's JSON report."""
    payload: object = json.loads(output or "{}")
    raw = (object_dict(payload) or {}).get("diagnostics")
    if not is_object_list(raw):
        return []
    mapped = [item for entry in raw if (item := object_dict(entry)) is not None]
    return [item for item in mapped if item.get("severity") == "error"]


def oxlint_file(lint_path: Path) -> tuple[list[dict[str, object]] | None, str]:
    """Lint one file with the first oxlint that works; None means that none did."""
    last_error = "oxlint could not be run"
    for oxlint in oxlint_candidates():
        result = run(
            [oxlint, "-c", str(_OXLINT_CONFIG), "-f", "json", "--", str(lint_path)]
        )
        if result.returncode not in {0, 1}:
            last_error = result.stderr or result.stdout or last_error
            continue
        try:
            return _errors(result.stdout), ""
        except json.JSONDecodeError:
            last_error = result.stdout
    return None, last_error


def _span_line(item: dict[str, object]) -> int:
    labels = item.get("labels")
    first = object_dict(labels[0]) if is_object_list(labels) and labels else None
    span = object_dict((first or {}).get("span"))
    line = (span or {}).get("line")
    return line if isinstance(line, int) else 1


def _format_diagnostic(
    item: dict[str, object], *, origin: Path, start_line: int
) -> str:
    code = str(item.get("code", "oxlint"))
    message = str(item.get("message", ""))
    return f"{origin}:{start_line + _span_line(item) - 1}: {code}: {message}"


def require_oxlint() -> bool:
    if oxlint_candidates():
        return True
    print("js_gate.py: oxlint could not be run; not a violation", file=sys.stderr)
    return False


def lint_one(lint_path: Path, origin: Path, start_line: int) -> tuple[list[str], bool]:
    """Return the findings, and whether no oxlint could run."""
    errors, problem = oxlint_file(lint_path)
    if errors is None:
        print(problem, file=sys.stderr)
        return [], True
    findings = [
        _format_diagnostic(item, origin=origin, start_line=start_line)
        for item in errors
    ]
    return findings, False
