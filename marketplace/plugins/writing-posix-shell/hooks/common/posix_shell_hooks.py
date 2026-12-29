# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/shell_hooks.py.tmpl
# Regenerate with: just hooks
"""Advisory host-neutral bodies. Run only the resolver's static --run mode."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))
from file_predicate import accepts_file, classify, config_root, owns_dialect

if TYPE_CHECKING:
    from shell_support import Classification

_HERE = Path(__file__).resolve().parent
_PLUGIN = _HERE.parents[1]


def _run(
    command: list[str], root: Path, payload: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=root,
        input=payload,
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )


def _repo() -> Path:
    current = Path.cwd().resolve()
    result = _run(["git", "rev-parse", "--show-toplevel"], current)
    return Path(result.stdout.removesuffix("\n")) if result.returncode == 0 else current


def _ledger(
    operation: str, root: Path, payload: str
) -> subprocess.CompletedProcess[str]:
    helper = os.environ.get("WRITING_POSIX_SHELL_TOUCH_LEDGER", str(_HERE / "posix_shell_touch_ledger.py"))
    return _run([sys.executable, "-I", helper, operation, str(root)], root, payload)


def _enabled(root: Path) -> bool:
    result = _run(["bash", str(_HERE / "opt_in.sh"), str(root)], root)
    return result.returncode == 0 and result.stdout.strip() == "enabled"


def _advisory(kind: str, message: str) -> None:
    context = f"writing-posix-shell {kind} advisory (read-only):\n{message[:8000]}\nHooks never satisfy DONE. Run the project gate and scoped behavioral tests. Hook silence is unknown."
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "Stop" if kind == "Stop" else "PostToolUse",
                    "additionalContext": context,
                }
            }
        )
    )


def _debug(message: str) -> None:
    """Explain a hook decision on stderr, only when WRITING_POSIX_SHELL_HOOK_DEBUG=1."""
    if os.environ.get("WRITING_POSIX_SHELL_HOOK_DEBUG") == "1":
        try:
            print(f"writing-posix-shell hook: {message}", file=sys.stderr)
        except OSError:
            pass


_NOT_OPTED_IN = (
    "skip: not opted in (marker .claude/writing-posix-shell-gate.local missing or tracked by git)"
)


def _inside(root: Path, path: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _unusable_reason(root: Path, path: Path) -> str | None:
    """Why an edited path gets no check, or None when it may be checked."""
    if not path.is_file():
        return f"skip: file does not exist ({path})"
    return None if _enabled(root) else _NOT_OPTED_IN


def _edit_event(event: object) -> tuple[Path, str] | None:
    """Return the edited path and the event the ledger stores for it."""
    match event:
        case {"tool_input": {"file_path": str(value)}} if value and "\0" not in value:
            path = Path(os.path.normpath(Path.cwd() / value))
            # Ledger identity must use the same absolute lexical path as checks.
            normalized = cast("dict[str, object]", event).copy()
            normalized["tool_input"] = {"file_path": str(path)}
            return path, json.dumps(normalized)
        case _:
            return None


def _stop_path(root: Path, payload: str) -> Path | None:
    """Return the file edited in this session, once, when it may be checked."""
    touch = _ledger("consume", root, payload)
    if touch.returncode:
        _debug("skip: no edit record to consume for this session")
        return None
    if not _enabled(root):
        _debug(_NOT_OPTED_IN)
        return None
    path = Path(touch.stdout.removesuffix("\n"))
    if not accepts_file(root, path):
        _debug(f"skip: {path} is not a file this plugin owns")
        return None
    return path


def _edited_path(root: Path, event: object) -> Path | None:
    """Return the edited file when it may be checked, and record the edit."""
    edit = _edit_event(event)
    if edit is None:
        _debug("skip: no file_path in hook input")
        return None
    path, payload = edit
    if not _inside(root, path):
        _debug(f"skip: path outside project ({path})")
        return None
    reason = _unusable_reason(root, path)
    if reason:
        # Invalidate a matching stale touch even when the marker was removed.
        _debug(reason)
        _ledger("forget", root, payload)
        return None
    classified = classify(root, path)
    if owns_dialect(classified.dialect):
        _ledger("record", root, payload)
        return path
    _debug(
        f"skip: {path} is not owned by writing-posix-shell "
        f"(dialect {classified.dialect}: {classified.reason})"
    )
    _ledger("forget", root, payload)
    _advise_routing(path, classified)
    return None


def _advise_routing(path: Path, classified: Classification) -> None:
    """Ask for a dialect declaration when a shell file does not state its own."""
    shell_file = (
        path.suffix in {".sh", ".bash", ".bats"}
        or classified.reason != "no static shell evidence"
    )
    if classified.dialect == "unknown" and shell_file:
        _advisory(
            "routing",
            f"{str(path)!r}: {classified.reason}; declare the dialect in shell-conventions.toml.",
        )


def _run_gate(root: Path, path: Path, kind: str) -> None:
    resolver = os.environ.get(
        "WRITING_POSIX_SHELL_GATE_RESOLVER",
        str(_PLUGIN / "skills/writing-posix-shell/resolve_gate.sh"),
    )
    result = _run(
        ["bash", resolver, "--run", str(config_root(root, path)), str(path)], root
    )
    _debug(f"ran: static gate exited {result.returncode}")
    if result.returncode:
        _advisory(kind, result.stdout + result.stderr)


def main() -> int:
    try:
        payload = sys.stdin.read()
        event: object = json.loads(payload)
        root = _repo()
        stop = sys.argv[1] == "stop"
        path = _stop_path(root, payload) if stop else _edited_path(root, event)
        if path is not None:
            _run_gate(root, path, "Stop" if stop else "static")
    except (
        ImportError,
        OSError,
        RuntimeError,
        ValueError,
        subprocess.TimeoutExpired,
    ) as error:
        # Hooks are advisory; deterministic completion requires the project gate.
        _debug(f"skip: hook error {error!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
