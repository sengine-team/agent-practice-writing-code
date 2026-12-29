"""Marketplace-level checks for each staged host and mode."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from components import load_components
from marketplace_build.layout import BUILD_MARKER, MARKETPLACE_BASENAME

from .common import expect, json_list, json_object, read_json
from .plugins import validate_claude_plugin_entry, validate_codex_plugin_entry

if TYPE_CHECKING:
    from collections.abc import Callable

    from .common import JsonObject, JsonValue

ROOT = Path(__file__).resolve().parents[2]


def validate(dist_root: Path) -> list[str]:
    """Validate all staged Claude + Codex marketplaces under dist_root."""
    errors: list[str] = []
    for host in ("claude", "codex"):
        for mode in ("local", "repo"):
            _validate_staged_marketplace(
                host=host, mode=mode, dist_root=dist_root, errors=errors
            )
    return errors


def _validate_staged_marketplace(
    *, host: str, mode: str, dist_root: Path, errors: list[str]
) -> None:
    target = dist_root / f"{host}-{mode}"
    expect(
        (target / BUILD_MARKER).is_file(),
        f"{target} missing build marker",
        errors,
    )
    if host == "claude":
        marketplace = read_json(target / ".claude-plugin" / "marketplace.json", errors)
        _validate_claude_marketplace(marketplace, target, mode, errors)
    else:
        marketplace = read_json(
            target / ".agents" / "plugins" / "marketplace.json", errors
        )
        _validate_codex_marketplace(marketplace, target, mode, errors)


# ---------------------------------------------------------------------------
# Marketplace-level checks
# ---------------------------------------------------------------------------


def _validate_claude_marketplace(
    marketplace: JsonObject | None,
    target: Path,
    mode: str,
    errors: list[str],
) -> None:
    if marketplace is None:
        return
    _expect_marketplace_name(marketplace, target, mode, errors)
    expect(
        marketplace.get("$schema")
        == "https://anthropic.com/claude-code/marketplace.schema.json",
        f"{target} marketplace $schema must be "
        "https://anthropic.com/claude-code/marketplace.schema.json",
        errors,
    )
    _validate_plugin_entries(marketplace, target, errors, validate_claude_plugin_entry)


def _validate_codex_marketplace(
    marketplace: JsonObject | None,
    target: Path,
    mode: str,
    errors: list[str],
) -> None:
    if marketplace is None:
        return
    _expect_marketplace_name(marketplace, target, mode, errors)
    _validate_plugin_entries(marketplace, target, errors, validate_codex_plugin_entry)


def _expect_marketplace_name(
    marketplace: JsonObject, target: Path, mode: str, errors: list[str]
) -> None:
    expect(
        marketplace.get("name") == f"{MARKETPLACE_BASENAME}-{mode}",
        f"{target} marketplace name must be {MARKETPLACE_BASENAME}-{mode}",
        errors,
    )


def _validate_plugin_entries(
    marketplace: JsonObject,
    target: Path,
    errors: list[str],
    validate_entry: Callable[[JsonObject, Path, list[str]], None],
) -> None:
    plugins = json_list(marketplace.get("plugins"), f"{target} plugins", errors)
    if plugins is None:
        return
    _expect_registry_plugin_set(plugins, target=target, errors=errors)
    for item in plugins:
        entry = json_object(item, f"{target} plugin entry", errors)
        if entry is None:
            continue
        validate_entry(entry, target, errors)


def _registry_plugin_names() -> list[str]:
    return [component.name for component in load_components(ROOT / "components.toml")]


def _expect_registry_plugin_set(
    plugins: list[JsonValue], *, target: Path, errors: list[str]
) -> None:
    """Require staged plugin names to match the component registry order and set."""
    names: list[str] = []
    for item in plugins:
        if isinstance(item, dict):
            name = item.get("name")
            if isinstance(name, str):
                names.append(name)
    expected = _registry_plugin_names()
    expect(
        names == expected,
        f"{target} plugins must match components.toml order: expected {expected}, got {names}",
        errors,
    )
