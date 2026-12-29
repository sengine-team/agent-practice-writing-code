"""Run a project's behavioral tests in every required shell."""

from __future__ import annotations

import json
import shlex
import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from posix_targets import ShellTarget, print_version, resolve_shells
from shell_gate_common import command

if TYPE_CHECKING:
    from shell_config import ShellConfig


def run_matrix(root: Path, config: ShellConfig, *, has_test_command: bool) -> int:
    recipes = dict(config.posix_tests)
    # An opaque test command cannot be adapted by repeating it. Partial explicit
    # recipes likewise cannot fall back to guessed selection for other targets.
    default = not recipes and not has_test_command
    status = 0
    for target in resolve_shells(config):
        print_version(root, target)
        recipe = recipes.get(target.name)
        if recipe is not None:
            print(f"test: {target.name}: {recipe}", flush=True)
            code = run_recipe(recipe, root)
        elif default:
            code, recipe = _shellspec(root, target)
        else:
            print(
                f"test: incomplete: no interpreter-selecting recipe for {target.name}"
            )
            code = 2
        _matrix_result(target, recipe, code)
        status = max(status, code)
    return status


def run_recipe(recipe: str, root: Path) -> int:
    return command(["/bin/sh", "-c", recipe], root)[0]


def _matrix_result(target: ShellTarget, recipe: str | None, status: int) -> None:
    print(
        "matrix: "
        + json.dumps(
            {
                "target": target.name,
                "argv": target.argv,
                "recipe": recipe,
                "status": status,
            }
        ),
        flush=True,
    )


def _shellspec(root: Path, target: ShellTarget) -> tuple[int, str]:
    if shutil.which("shellspec") is None:
        print("note: missing required command shellspec")
        return 2, "shellspec --shell <target adapter> --fail-no-examples"
    # ShellSpec's selector is a single executable path. A temporary adapter
    # preserves busybox/ash and bash/--posix as separate argv elements, including
    # executable paths containing whitespace. It is created only in --full.
    with tempfile.TemporaryDirectory(prefix="posix-shellspec-") as directory:
        scratch = Path(directory)
        scratch.chmod(0o755)
        (scratch / ".nobackup").touch()
        adapter = scratch / "shell"
        executable = shutil.which(target.argv[0])
        if executable is None:
            return 2, "shellspec --shell <missing target> --fail-no-examples"
        adapter.write_text(
            "#!/bin/sh\nexec " + shlex.join([executable, *target.argv[1:]]) + ' "$@"\n',
            encoding="utf-8",
        )
        adapter.chmod(0o755)
        argv = ["shellspec", "--shell", str(adapter), "--fail-no-examples"]
        recipe = shlex.join(argv)
        print(f"test: {target.name}: {recipe}", flush=True)
        counted, output = command([*argv, "--count"], root, capture=True)
        counts = output.strip().split()
        if (
            counted
            or len(counts) != 2
            or not all(value.isdigit() for value in counts)
            or int(counts[1]) == 0
        ):
            print(
                f"test: incomplete: no countable behavioral examples for {target.name}"
            )
            return 2, recipe
        code, _ = command(argv, root)
        return code, recipe
