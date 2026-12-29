# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/shell_values.py.tmpl
# Regenerate with: just hooks
"""Typed readers for values parsed from shell-conventions.toml and shfmt JSON."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import TypeGuard


def valid_relative_path(path: str, *, field: str) -> str:
    candidate = Path(path)
    if not path or candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"{field} must be an exact root-relative path: {path!r}")
    if any(character in path for character in "*?["):
        raise ValueError(f"{field} must not contain a glob: {path!r}")
    return candidate.as_posix()


def string(value: object, *, field: str, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ValueError(f"{field} must be a nonempty string")
    return value


def string_list(value: object, *, field: str) -> tuple[str, ...]:
    if not is_object_list(value):
        raise ValueError(f"{field} must be an array of strings")
    result = tuple(string(item, field=field) for item in value)
    if len(set(result)) != len(result):
        raise ValueError(f"{field} must not contain duplicate values")
    return result


def table(value: object, *, field: str) -> dict[str, object]:
    if not is_object_table(value):
        raise ValueError(f"{field} must be a table")
    return value


def is_object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def is_object_table(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def optional_string(table: dict[str, object], key: str, field: str) -> str | None:
    """Read one optional setting, named field.key in any error."""
    value = table.get(key)
    if value is None:
        return None
    return string(value, field=f"{field}.{key}")


def literal_word(word: object) -> str | None:
    if not is_object_table(word):
        return None
    value = word.get("Value")
    if word.get("Type") in {"Lit", "SglQuoted"} and isinstance(value, str):
        return value
    parts = word.get("Parts")
    if not is_object_list(parts):
        return None
    fragments = [literal_word(part) for part in parts]
    return (
        "".join(fragment for fragment in fragments if fragment is not None)
        if all(fragment is not None for fragment in fragments)
        else None
    )


def function_names(tree: object) -> frozenset[str]:
    if is_object_list(tree):
        return frozenset[str]().union(*(function_names(child) for child in tree))
    if not is_object_table(tree):
        return frozenset()
    name = tree.get("Name")
    if tree.get("Type") == "FuncDecl" and is_object_table(name):
        value = name.get("Value")
        return frozenset({value}) if isinstance(value, str) else frozenset()
    return frozenset[str]().union(*(function_names(child) for child in tree.values()))
