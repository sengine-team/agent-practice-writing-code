"""Strict loader for the repository component registry (`components.toml`)."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence
    from typing import TypeGuard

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

    if not _is_str_object_table(loaded):
        raise ValueError(f"{registry_path}: root must be a table")

    unknown_root = sorted(set(loaded) - _ALLOWED_ROOT_FIELDS)
    if unknown_root:
        raise ValueError(f"{registry_path}: unknown top-level fields: {unknown_root}")

    plugins_val = loaded.get("plugin")
    if plugins_val is None:
        raise ValueError(f"{registry_path}: missing [[plugin]] entries")
    if not _is_object_list(plugins_val):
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
    if not _is_str_object_table(entry):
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
        index=index,
        name=name,
        registry_path=registry_path,
        repo_root=repo_root,
    )
    return Component(name=name, root=root, test_command=test_command)


def _parse_test_command(
    test_val: object,
    *,
    index: int,
    name: str,
    registry_path: Path,
    repo_root: Path,
) -> tuple[str, ...]:
    if not _is_object_list(test_val) or not test_val:
        raise ValueError(
            f"{registry_path}: plugin[{index}] ({name}) test must be a non-empty array"
        )
    command: list[str] = []
    for item_index, item in enumerate(test_val):
        if not isinstance(item, str) or not item:
            raise ValueError(
                f"{registry_path}: plugin[{index}] ({name}) test[{item_index}] "
                "must be a non-empty string"
            )
        _reject_command_outside_repo(
            item,
            index=index,
            name=name,
            item_index=item_index,
            registry_path=registry_path,
            repo_root=repo_root,
        )
        command.append(item)
    return tuple(command)


def _reject_command_outside_repo(
    item: str,
    *,
    index: int,
    name: str,
    item_index: int,
    registry_path: Path,
    repo_root: Path,
) -> None:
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
            raise ValueError(
                f"{registry_path}: plugin[{index}] ({name}) test[{item_index}] "
                f"path outside repository: {item}"
            ) from exc


def _require_nonempty_str(value: object, *, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _is_str_object_table(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def _is_object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def run_component_tests(registry: Path, *, repo_root: Path | None = None) -> int:
    """Run each component test command in registry order. Print each name once."""
    root = repo_root if repo_root is not None else registry.resolve().parent
    failed = 0
    for component in load_components(registry):
        print(f"==> {component.name}", flush=True)
        result = subprocess.run(list(component.test_command), cwd=root, check=False)
        if result.returncode != 0 and failed == 0:
            failed = result.returncode
    return failed


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load or run the component registry.")
    parser.add_argument(
        "--registry",
        type=Path,
        default=Path("components.toml"),
        help="Path to components.toml (default: ./components.toml)",
    )
    parser.add_argument(
        "--run-tests",
        action="store_true",
        help="Run each component test command in registry order.",
    )
    args = parser.parse_args(argv)
    registry = args.registry
    if args.run_tests:
        return run_component_tests(registry)
    for component in load_components(registry):
        print(component.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
