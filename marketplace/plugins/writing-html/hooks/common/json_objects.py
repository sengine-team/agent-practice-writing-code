"""Narrow a parsed JSON or TOML value to a string-keyed table."""

from __future__ import annotations


def object_dict(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return None
    parsed: dict[str, object] = {}
    raw_keys: list[object] = [*value]
    for key in raw_keys:
        if not isinstance(key, str):
            return None
        parsed[key] = value[key]
    return parsed
