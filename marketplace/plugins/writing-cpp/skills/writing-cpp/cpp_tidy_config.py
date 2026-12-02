"""Reading a project's .clang-tidy file for cpp_gate.py: the few keys the resolver needs."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


@dataclass(frozen=True)
class TidyConfig:
    """The parts of a .clang-tidy file the resolver reads. Inheritance is not resolved."""

    checks: tuple[str, ...] | None
    warnings_as_errors: str
    inherits: bool

    @property
    def enables_nothing(self) -> bool:
        return self.checks is not None and all(c.startswith("-") for c in self.checks)


def _quoted_scalar(text: str, later: Sequence[str]) -> str:
    """A quoted value that may continue on the lines after the key."""
    quote, body = text[0], text[1:]
    rest = iter(later)
    while quote not in body:
        body += " " + next(rest, quote).strip()
    return body.split(quote)[0]


def _block_list(later: Sequence[str]) -> str:
    """The indented lines under a key, flattened to one string."""
    block: list[str] = []
    for following in later:
        if following.strip() and not following[:1].isspace():
            break
        block.append(following.strip().removeprefix("- ").strip())
    return " ".join(part for part in block if part)


def _yaml_value(lines: Sequence[str], key: str) -> str | None:
    """A top-level scalar or list from a .clang-tidy file, flattened to one string."""
    pattern = re.compile(rf"^{key}\s*:\s*(.*)$")
    for index, line in enumerate(lines):
        match = pattern.match(line)
        if match is None:
            continue
        text = match.group(1).split(" #")[0].strip()
        later = lines[index + 1 :]
        if text[:1] in ("'", '"'):
            return _quoted_scalar(text, later)
        if text and text not in (">", "|", ">-", "|-"):
            return text
        return _block_list(later)
    return None


def read_tidy_config(path: Path) -> TidyConfig:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    checks = _yaml_value(lines, "Checks")
    errors = _yaml_value(lines, "WarningsAsErrors") or ""
    inherit = (_yaml_value(lines, "InheritParentConfig") or "").lower()
    parsed = None
    if checks is not None:
        parsed = tuple(
            part.strip() for part in re.split(r"[,\s]+", checks) if part.strip()
        )
    return TidyConfig(parsed, errors.strip(), inherit in ("true", "yes", "on"))
