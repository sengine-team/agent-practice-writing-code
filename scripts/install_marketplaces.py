"""Add, replace and remove this repo's marketplace in a host's own list."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from install_host_cli import run_command, run_json
from install_records import MARKETPLACE, marketplace_paths, marketplace_plugins

if TYPE_CHECKING:
    from collections.abc import Sequence


def reconcile_marketplace(
    host: str,
    root: Path,
    *,
    root_key: str,
    add_extra: Sequence[str] = (),
    update_existing: bool = False,
) -> bool:
    marketplaces = marketplace_paths(
        run_json((host, "plugin", "marketplace", "list", "--json")), root_key=root_key
    )
    existing = marketplaces.get(MARKETPLACE)
    replaced = existing is not None and not _same_path(existing, root)
    if replaced:
        run_command((host, "plugin", "marketplace", "remove", MARKETPLACE))
        existing = None
    if existing is None:
        run_command((host, "plugin", "marketplace", "add", str(root), *add_extra))
    elif update_existing:
        run_command((host, "plugin", "marketplace", "update", MARKETPLACE))
    return replaced


def remove_marketplace_if_unused(host: str, *, root_key: str) -> None:
    marketplaces = marketplace_paths(
        run_json((host, "plugin", "marketplace", "list", "--json")), root_key=root_key
    )
    remaining = marketplace_plugins(
        run_json((host, "plugin", "list", "--json")),
        enabled_only=False,
        user_scope_only=False,
    )
    if not remaining and MARKETPLACE in marketplaces:
        run_command((host, "plugin", "marketplace", "remove", MARKETPLACE))


def _same_path(left: str, right: Path) -> bool:
    return Path(left).resolve() == right.resolve()
