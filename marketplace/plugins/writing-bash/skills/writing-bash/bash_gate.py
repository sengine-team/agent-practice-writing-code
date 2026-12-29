"""Read-only Bash checks and an explicitly requested project gate.

The header reader intentionally accepts only literal top-level set commands in
an initial contiguous block. Unsupported option expressions are incomplete;
no shell code is evaluated to discover policy or commands.
"""

from __future__ import annotations

import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))

from bash_static import SHELLCHECK_OPTIONAL, BashRun, note_incomplete
from shell_gate_cli import ShellGate, main
from shell_gate_common import command

if TYPE_CHECKING:
    from collections.abc import Sequence

    from shell_config import ShellConfig


def _defaults() -> dict[str, str]:
    helper = shlex.quote(str(Path(__file__).resolve().with_name("resolve_gate.sh")))
    return {
        "syntax": f"{helper} --run .  # includes strict-header and AST policy",
        "format": "shfmt -d <owned Bash/Bats files>",
        "lint": f"shellcheck --shell=bash --enable={SHELLCHECK_OPTIONAL} <Bash files>; shellcheck --shell=bats <Bats files>",
        "test": "bats <discovered Bats tests>",
    }


def _run_static(root: Path, config: ShellConfig, files: Sequence[str]) -> int:
    return BashRun(root, config).check(files)


def _run_full(root: Path, config: ShellConfig, commands: dict[str, str]) -> int:
    run = BashRun(root, config)
    status = run.check(())
    if status:
        return status
    for role in ("syntax", "format", "lint", "test"):
        if recipe := commands.get(role):
            print(f"{role}: {recipe}", flush=True)
            if code := command(["bash", "-c", recipe], root)[0]:
                return code
    return 0 if "test" in commands else _run_bats(root, run.bats)


def _run_bats(root: Path, bats: Sequence[Path]) -> int:
    if not bats:
        return note_incomplete("test: incomplete: no behavioral tests found")
    argv = ["bats", *(str(path) for path in bats)]
    counted, output = command(["bats", "--count", *argv[1:]], root, capture=True)
    if counted:
        return counted
    if not output.strip().isdigit() or int(output.strip()) == 0:
        return note_incomplete("test: incomplete: no behavioral cases found")
    print(f"test: {shlex.join(argv)}", flush=True)
    return command(argv, root)[0]


if __name__ == "__main__":
    sys.exit(main(None, ShellGate("bash", _defaults, _run_static, _run_full)))
