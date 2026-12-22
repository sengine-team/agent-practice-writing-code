"""The data cpp_gate.py plans from: tidy groups and the report of what governs a project."""

from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cpp_project import SHIPPED_TIDY

if TYPE_CHECKING:
    from cpp_database import Database
    from cpp_project import Override


@dataclass(frozen=True)
class TidyGroup:
    """Files tidied with one command. kind says where the rules come from."""

    kind: Literal["project", "override", "shipped"]
    config: str
    files: tuple[str, ...]
    forced: bool


@dataclass
class Report:
    """Everything the resolver decided about a project, before any command runs."""

    root: Path
    skill_dir: Path
    overrides: list[Override]
    database: Database | None
    units: list[str]
    headers: list[str]
    groups: list[TidyGroup] = field(default_factory=list)
    format_file: str = ""
    notes: list[str] = field(default_factory=list)
    # Named headers no translation unit in the database includes: a check that cannot be made.
    unchecked: list[str] = field(default_factory=list)
    # Named `.h` files that are not C++: nothing for this gate to check.
    not_cpp: list[str] = field(default_factory=list)

    @property
    def shipped_tidy(self) -> Path:
        return self.skill_dir / SHIPPED_TIDY

    def is_shipped_copy(self, rel: str, shipped: str) -> bool:
        return _same_bytes(self.root / rel, self.skill_dir / shipped)


def _same_bytes(left: Path, right: Path) -> bool:
    try:
        return (
            hashlib.sha256(left.read_bytes()).digest()
            == hashlib.sha256(right.read_bytes()).digest()
        )
    except OSError:
        return False
