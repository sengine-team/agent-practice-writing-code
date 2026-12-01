"""Shared JSON types and error-collecting helpers for marketplace validation."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path
    from typing import TypeGuard

type JsonValue = (
    str | int | float | bool | dict[str, "JsonValue"] | list["JsonValue"] | None
)
type JsonObject = dict[str, JsonValue]


def _is_json_object(v: object) -> TypeGuard[JsonObject]:
    return isinstance(v, dict)


def read_json(path: Path, errors: list[str]) -> JsonObject | None:
    try:
        data: object = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        errors.append(f"{path} missing")
        return None
    except json.JSONDecodeError as exc:
        errors.append(f"{path} invalid JSON: {exc}")
        return None
    if not _is_json_object(data):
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
