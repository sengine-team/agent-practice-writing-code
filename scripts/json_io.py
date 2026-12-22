"""JSON types and file read/write helpers shared by the build and validation scripts."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, TypeGuard

if TYPE_CHECKING:
    from pathlib import Path

type JsonValue = (
    str | int | float | bool | dict[str, "JsonValue"] | list["JsonValue"] | None
)
type JsonObject = dict[str, JsonValue]


def is_json_object(value: object) -> TypeGuard[JsonObject]:
    # JSON objects always have string keys; isinstance on dict is sufficient here.
    return isinstance(value, dict)


def is_object_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def is_object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def read_json_value(path: Path) -> object:
    """Parse the JSON file at *path*. Raises on a missing file or invalid JSON."""
    return json.loads(path.read_text(encoding="utf-8"))


def read_json_object(path: Path) -> JsonObject:
    """Parse the JSON file at *path*, which must hold an object."""
    data = read_json_value(path)
    if not is_json_object(data):
        raise TypeError(f"{path} must contain a JSON object")
    return data


def dumps_json(data: object, *, sort_keys: bool = False) -> str:
    """Serialize *data* the way every generated JSON file here is written."""
    return json.dumps(data, indent=2, sort_keys=sort_keys) + "\n"


def write_json(path: Path, data: object, *, sort_keys: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        dumps_json(data, sort_keys=sort_keys), encoding="utf-8", newline="\n"
    )
