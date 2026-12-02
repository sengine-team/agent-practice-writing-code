"""Shared JSON types and error-collecting helpers for marketplace validation."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from json_io import JsonObject, JsonValue, is_json_object, read_json_value

if TYPE_CHECKING:
    from pathlib import Path

__all__ = [
    "JsonObject",
    "JsonValue",
    "expect",
    "json_list",
    "json_object",
    "read_json",
]


def read_json(path: Path, errors: list[str]) -> JsonObject | None:
    try:
        data = read_json_value(path)
    except FileNotFoundError:
        errors.append(f"{path} missing")
        return None
    except json.JSONDecodeError as exc:
        errors.append(f"{path} invalid JSON: {exc}")
        return None
    if not is_json_object(data):
        errors.append(f"{path} must contain a JSON object")
        return None
    return data


def json_object(value: JsonValue, label: str, errors: list[str]) -> JsonObject | None:
    if not isinstance(value, dict):
        errors.append(f"{label} must be a JSON object")
        return None
    return value


def json_list(
    value: JsonValue, label: str, errors: list[str]
) -> list[JsonValue] | None:
    if not isinstance(value, list):
        errors.append(f"{label} must be a JSON list")
        return None
    return value


def expect(condition: bool, message: str, errors: list[str]) -> None:
    if not condition:
        errors.append(message)
