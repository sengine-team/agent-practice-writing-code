"""Read the plugin and marketplace listings that the host CLIs print."""

from __future__ import annotations

from functools import cache

from build_marketplace import enumerate_plugins
from json_io import is_object_dict, is_object_list
from marketplace_build.layout import ROOT

MARKETPLACE = "agent-practice-writing-code-local"


@cache
def plugin_names() -> frozenset[str]:
    return frozenset(plugin.name for plugin in enumerate_plugins(ROOT))


def records(value: object, key: str) -> list[object]:
    raw: object = value.get(key, []) if is_object_dict(value) else value
    if not is_object_list(raw):
        raise RuntimeError("marketplace list JSON must contain a list")
    return raw


def marketplace_paths(value: object, *, root_key: str) -> dict[str, str]:
    marketplaces: dict[str, str] = {}
    for record in records(value, "marketplaces"):
        if not is_object_dict(record):
            continue
        name = record.get("name")
        root = record.get(root_key)
        if isinstance(name, str) and isinstance(root, str):
            marketplaces[name] = root
    return marketplaces


def installed_names(value: object) -> set[str]:
    names: set[str] = set()
    for record in records(value, "plugins") + records(value, "installed"):
        if not is_object_dict(record):
            continue
        name = record.get("name")
        if isinstance(name, str):
            names.add(name)
            continue
        plugin_id = record.get("id")
        if isinstance(plugin_id, str):
            names.add(plugin_id.partition("@")[0])
    return names


def marketplace_plugins(
    value: object, *, enabled_only: bool, user_scope_only: bool
) -> set[str]:
    items = records(value, "plugins") + records(value, "installed")
    matched = (
        _matching_marketplace_plugin(
            record, enabled_only=enabled_only, user_scope_only=user_scope_only
        )
        for record in items
    )
    return {plugin for plugin in matched if plugin is not None}


def _matching_marketplace_plugin(
    record: object, *, enabled_only: bool, user_scope_only: bool
) -> str | None:
    if not is_object_dict(record):
        return None
    selector = _record_selector(record)
    if selector is None:
        return None
    plugin, separator, marketplace = selector.partition("@")
    resolved_marketplace = marketplace if separator else record.get("marketplaceName")
    if resolved_marketplace != MARKETPLACE or plugin not in plugin_names():
        return None
    if enabled_only and record.get("enabled") is False:
        return None
    scope = record.get("scope")
    if user_scope_only and scope is not None and scope != "user":
        return None
    return plugin


def _record_selector(record: dict[str, object]) -> str | None:
    for key in ("id", "pluginId", "name"):
        candidate = record.get(key)
        if isinstance(candidate, str):
            return candidate
    return None
