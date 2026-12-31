"""Strict loader for the repository component registry (`components.toml`)."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from json_io import is_object_dict, is_object_list

if TYPE_CHECKING:
    from collections.abc import Sequence

_ALLOWED_PLUGIN_FIELDS = frozenset({"name", "test"})
_ALLOWED_ROOT_FIELDS = frozenset({"plugin"})


@dataclass(frozen=True, slots=True)
class Component:
    """One registered plugin and the command that runs its focused tests."""

    name: str
    root: Path
    test_command: tuple[str, ...]


def load_components(path: Path) -> list[Component]:
    """Load and validate the ordered plugin registry at ``path``.

    Rejects duplicate names, unknown fields, missing plugin roots, non-string
    command items, and command paths that resolve outside the repository.
    """
    registry_path = path.resolve()
    if not registry_path.is_file():
        raise FileNotFoundError(f"component registry not found: {registry_path}")

    try:
        loaded: object = tomllib.loads(registry_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{registry_path}: invalid TOML: {exc}") from exc

    if not is_object_dict(loaded):
        raise ValueError(f"{registry_path}: root must be a table")

    unknown_root = sorted(set(loaded) - _ALLOWED_ROOT_FIELDS)
    if unknown_root:
        raise ValueError(f"{registry_path}: unknown top-level fields: {unknown_root}")

    plugins_val = loaded.get("plugin")
    if plugins_val is None:
        raise ValueError(f"{registry_path}: missing [[plugin]] entries")
    if not is_object_list(plugins_val):
        raise ValueError(f"{registry_path}: plugin must be an array of tables")
    if not plugins_val:
        raise ValueError(f"{registry_path}: [[plugin]] list must not be empty")

    repo_root = registry_path.parent
    seen: set[str] = set()
    components: list[Component] = []
    for index, entry in enumerate(plugins_val):
        components.append(
            _parse_plugin_entry(
                entry,
                index=index,
                registry_path=registry_path,
                repo_root=repo_root,
                seen=seen,
            )
        )
    return components


def _parse_plugin_entry(
    entry: object,
    *,
    index: int,
    registry_path: Path,
    repo_root: Path,
    seen: set[str],
) -> Component:
    if not is_object_dict(entry):
        raise ValueError(f"{registry_path}: plugin[{index}] must be a table")

    unknown = sorted(set(entry) - _ALLOWED_PLUGIN_FIELDS)
    if unknown:
        raise ValueError(f"{registry_path}: plugin[{index}] unknown fields: {unknown}")

    name = _require_nonempty_str(
        entry.get("name"),
        label=f"{registry_path}: plugin[{index}] name",
    )
    if name in seen:
        raise ValueError(f"{registry_path}: duplicate plugin name: {name}")
    seen.add(name)

    root = (repo_root / "marketplace" / "plugins" / name).resolve()
    if not root.is_dir():
        raise ValueError(
            f"{registry_path}: plugin[{index}] ({name}) root missing: {root}"
        )

    test_command = _parse_test_command(
        entry.get("test"),
        label=f"{registry_path}: plugin[{index}] ({name}) test",
        repo_root=repo_root,
    )
    return Component(name=name, root=root, test_command=test_command)


def _parse_test_command(
    test_val: object, *, label: str, repo_root: Path
) -> tuple[str, ...]:
    if not is_object_list(test_val) or not test_val:
        raise ValueError(f"{label} must be a non-empty array")
    command: list[str] = []
    for item_index, item in enumerate(test_val):
        if not isinstance(item, str) or not item:
            raise ValueError(f"{label}[{item_index}] must be a non-empty string")
        _reject_command_outside_repo(
            item, label=f"{label}[{item_index}]", repo_root=repo_root
        )
        command.append(item)
    return tuple(command)


def _reject_command_outside_repo(item: str, *, label: str, repo_root: Path) -> None:
    """Reject path-like command items that resolve outside the repository."""
    if item in {".", ".."} or "/" in item or "\\" in item or item.startswith("~"):
        candidate = Path(item).expanduser()
        resolved = (
            candidate.resolve()
            if candidate.is_absolute()
            else (repo_root / candidate).resolve()
        )
        try:
            resolved.relative_to(repo_root.resolve())
        except ValueError as exc:
            raise ValueError(f"{label} path outside repository: {item}") from exc


def _require_nonempty_str(value: object, *, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _default_max_workers() -> int:
    return min(4, os.cpu_count() or 1)


def _run_one_component(component: Component, *, root: Path) -> tuple[int, str]:
    with tempfile.TemporaryDirectory(prefix=f"{component.name}-") as tmpdir:
        env = dict(os.environ, TMPDIR=tmpdir)
        result = subprocess.run(
            list(component.test_command),
            cwd=root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            check=False,
        )
        return result.returncode, result.stdout


def run_component_tests(
    registry: Path,
    *,
    repo_root: Path | None = None,
    max_workers: int | None = None,
) -> int:
    """Run component test commands concurrently, printing output in registry order."""
    root = repo_root if repo_root is not None else registry.resolve().parent
    components = load_components(registry)
    workers = max_workers if max_workers is not None else _default_max_workers()
    if workers < 1:
        raise ValueError(f"max_workers must be >= 1, got {workers}")
    effective_workers = min(workers, len(components))
    failed = 0
    with ThreadPoolExecutor(max_workers=effective_workers) as pool:
        futures = [
            (component, pool.submit(_run_one_component, component, root=root))
            for component in components
        ]
        for component, future in futures:
            returncode, output = future.result()
            print(f"==> {component.name}", flush=True)
            if output:
                _ = sys.stdout.write(output)
                if not output.endswith("\n"):
                    _ = sys.stdout.write("\n")
                sys.stdout.flush()
            if returncode != 0 and failed == 0:
                failed = returncode
    return failed


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load or run the component registry.")
    _ = parser.add_argument(
        "--registry",
        type=Path,
        default=Path("components.toml"),
        help="Path to components.toml (default: ./components.toml)",
    )
    _ = parser.add_argument(
        "--run-tests",
        action="store_true",
        help="Run each component test command concurrently, printing in registry order.",
    )
    _ = parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=None,
        help="Maximum concurrent component test suites (default: min(4, cpu_count)).",
    )
    args = parser.parse_args(argv)
    registry: Path = args.registry
    if args.run_tests:
        jobs: int | None = args.jobs
        return run_component_tests(registry, max_workers=jobs)
    for component in load_components(registry):
        print(component.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
