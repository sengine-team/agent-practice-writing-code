"""Read-only POSIX checks and an explicit behavioral interpreter matrix.

Only --full executes project recipes or behavioral tests. Runtime capability
probes use trusted constants, never candidate source or configuration recipes.
"""

from __future__ import annotations

import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))

from posix_matrix import run_matrix, run_recipe
from posix_static import SHELLCHECK_ENABLE, run_static
from posix_targets import resolve_shells
from shell_gate_cli import ShellGate, main

if TYPE_CHECKING:
    from shell_config import ShellConfig


def _defaults() -> dict[str, str]:
    helper = shlex.quote(str(Path(__file__).resolve().with_name("resolve_gate.sh")))
    return {
        "syntax": f"{helper} --run .  # includes strict-header policy and target -n checks",
        "format": "shfmt -d <owned POSIX files>",
        "lint": f"shellcheck --shell=sh {SHELLCHECK_ENABLE} <owned POSIX files>",
        "test": "shellspec --shell <explicit target adapter> --fail-no-examples  # each required target",
    }


def _run_full(root: Path, config: ShellConfig, commands: dict[str, str]) -> int:
    status = run_static(root, config, ())
    if status:
        return status
    for role in ("syntax", "format", "lint", "test"):
        if recipe := commands.get(role):
            print(f"{role}: {recipe}", flush=True)
            status = max(status, run_recipe(recipe, root))
    matrix = run_matrix(root, config, has_test_command="test" in commands)
    return max(status, matrix)


if __name__ == "__main__":
    gate = ShellGate("posix", _defaults, run_static, _run_full, resolve_shells)
    sys.exit(main(None, gate))
