# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/shell_hooks.py.tmpl
# Regenerate with: make hooks
"""Advisory host-neutral bodies. Run only the resolver's static --run mode."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parent))
from file_predicate import accepts_file, classify, config_root, owns_dialect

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
    helper = os.environ.get(
        "WRITING_POSIX_SHELL_TOUCH_LEDGER", str(_HERE / "posix_shell_touch_ledger.py")
    )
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


def main() -> int:
    try:
        payload = sys.stdin.read()
        event: object = json.loads(payload)
        root = _repo()
        mode = sys.argv[1]
        if mode == "stop":
            touch = _ledger("consume", root, payload)
            if touch.returncode or not _enabled(root):
                return 0
            path = Path(touch.stdout.removesuffix("\n"))
            if not accepts_file(root, path):
                return 0
        else:
            match event:
                case {"tool_input": {"file_path": str(value)}} if (
                    value and "\0" not in value
                ):
                    path = Path(os.path.normpath(Path.cwd() / value))
                    # Ledger identity must use the same absolute lexical path as checks.
                    normalized = cast("dict[str, object]", event).copy()
                    normalized["tool_input"] = {"file_path": str(path)}
                    payload = json.dumps(normalized)
                case _:
                    return 0
            path.relative_to(root)
            # Invalidate a matching stale touch even when the marker was removed.
            if not path.is_file() or not _enabled(root):
                _ledger("forget", root, payload)
                return 0
            classified = classify(root, path)
            if not owns_dialect(classified.dialect):
                _ledger("forget", root, payload)
                if classified.dialect == "unknown" and (
                    path.suffix in {".sh", ".bash", ".bats"}
                    or classified.reason != "no static shell evidence"
                ):
                    _advisory(
                        "routing",
                        f"{str(path)!r}: {classified.reason}; declare the dialect in shell-conventions.toml.",
                    )
                return 0
            _ledger("record", root, payload)
        resolver = os.environ.get(
            "WRITING_POSIX_SHELL_GATE_RESOLVER",
            str(_PLUGIN / "skills/writing-posix-shell/resolve_gate.sh"),
        )
        result = _run(
            ["bash", resolver, "--run", str(config_root(root, path)), str(path)], root
        )
        if result.returncode:
            _advisory(
                "Stop" if mode == "stop" else "static", result.stdout + result.stderr
            )
    except (ImportError, OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        # Hooks are advisory; deterministic completion requires the project gate.
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
