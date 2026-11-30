"""Good fixture: follows the writing-python §3 checklist; passes strict-config."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, override

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


@dataclass(frozen=True)
class Point:
    x: int
    y: int


class Base:
    def label(self) -> str:
        return "base"


class Child(Base):
    @override
    def label(self) -> str:
        return "child"


def total(values: Sequence[int]) -> int:
    return sum(values)


def lookup(table: Mapping[str, int], key: str) -> int | None:
    if key not in table:
        return None
    return table[key]


def append_name(name: str, log: list[str]) -> None:
    log.append(name)
