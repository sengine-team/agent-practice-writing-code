"""Refresh one documented TypeScript toolchain lock through an explicit command."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from doc_examples import (
    DocumentExampleInfrastructureError,
    canonical_toolchain_bytes,
    package_json_bytes,
    toolchain_directory,
    validate_staged_toolchain,
)
from doc_markers import parse_document

if TYPE_CHECKING:
    from collections.abc import Sequence

    from doc_markers import Toolchain


def refresh_document(
    document: Path,
    toolchains_root: Path,
    *,
    pnpm_command: Sequence[str] = ("pnpm",),
) -> Path:
    """Create or refresh only *document*'s exact toolchain directory.

    This command deliberately permits pnpm to contact the registry. Ordinary
    document tests never call it and require an existing offline cache instead.
    """
    examples = parse_document(document)
    if not examples:
        raise ValueError(f"{document}: no executable TypeScript examples")
    toolchain = examples[0].toolchain
    if any(example.toolchain != toolchain for example in examples):
        raise ValueError(f"{document}: examples do not share one toolchain")
    _require_pnpm(pnpm_command)
    toolchains_root.mkdir(parents=True, exist_ok=True)
    versions = toolchains_root / ".versions"
    versions.mkdir(exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="toolchain-", dir=versions))
    _relax_to_umask(staging)
    published = False
    try:
        _write_manifest_files(staging, toolchain)
        _refresh_lock(staging, pnpm_command)
        validate_staged_toolchain(staging, toolchain)
        target = toolchain_directory(toolchains_root, toolchain)
        _publish_staging(staging, target)
        published = True
        return target
    finally:
        if staging.exists() and not published:
            shutil.rmtree(staging)


def _relax_to_umask(directory: Path) -> None:
    """Give *directory* the mode a plain mkdir would have produced.

    mkdtemp hardcodes 0700 and ignores the umask, and the staging directory is
    published as the toolchain itself, so it would keep that mode forever and
    stay unreadable to every other uid.
    """
    current = os.umask(0o022)
    os.umask(current)
    directory.chmod(0o777 & ~current)


def _write_manifest_files(directory: Path, toolchain: Toolchain) -> None:
    (directory / "toolchain.json").write_bytes(canonical_toolchain_bytes(toolchain))
    (directory / "package.json").write_bytes(package_json_bytes(toolchain))


def _refresh_lock(directory: Path, pnpm_command: Sequence[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="typescript-doc-refresh-store-") as store:
        completed = subprocess.run(
            (
                *pnpm_command,
                "install",
                "--lockfile-only",
                "--ignore-scripts",
                "--store-dir",
                store,
            ),
            cwd=directory,
            check=False,
            capture_output=True,
            text=True,
        )
    if completed.returncode != 0:
        raise DocumentExampleInfrastructureError(
            "pnpm lock refresh failed:\n" + completed.stdout + completed.stderr
        )


def _publish_staging(staging: Path, target: Path) -> None:
    if target.exists() and not target.is_symlink():
        raise ValueError(f"toolchain target is not a pointer: {target}")
    pointer_stage = target.with_name(f".{target.name}.pointer")
    if pointer_stage.exists() or pointer_stage.is_symlink():
        raise ValueError(
            f"toolchain pointer staging path already exists: {pointer_stage}"
        )
    pointer_stage.symlink_to(
        Path(".versions") / staging.name,
        target_is_directory=True,
    )
    pointer_stage.replace(target)


def _require_pnpm(command: Sequence[str]) -> None:
    if not command or shutil.which(command[0]) is None:
        rendered = " ".join(command) if command else "pnpm"
        raise DocumentExampleInfrastructureError(f"lock refresh requires {rendered}")


def _toolchains_root(document: Path) -> Path:
    try:
        return document.parents[2] / "toolchains"
    except IndexError as error:
        raise ValueError(f"document path is too shallow: {document}") from error


def main(arguments: Sequence[str] | None = None) -> int:
    """Run the explicit one-document refresh command."""
    values = tuple(sys.argv[1:] if arguments is None else arguments)
    if len(values) != 2 or values[0] != "--document":
        raise SystemExit("usage: refresh_toolchain_locks.py --document <path>")
    document = Path(values[1])
    refresh_document(document, _toolchains_root(document))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
