"""Parse doc-example marker comments out of a Markdown reference document.

The first line of every ```python block declares what the block is:

    marker  := "# " kind ( " py=" version )?
    kind    := "good" | "bad-gate" | "bad-behavior" | "illustrative"
    version := digit "." digit+

A missing, unrecognized, or malformed marker is an error, never a default, so a
forgotten marker fails loudly instead of admitting an unchecked example.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from pathlib import Path

DEFAULT_VERSION: Final = "3.12"

KINDS: Final = frozenset({"good", "bad-gate", "bad-behavior", "illustrative"})

_BLOCK_RE: Final = re.compile(r"```python\n(.*?)```", re.DOTALL)
_MARKER_RE: Final = re.compile(
    r"^# (?P<kind>good|bad-gate|bad-behavior|illustrative)(?: py=(?P<version>\d\.\d+))?$"
)
_FRONTMATTER_RE: Final = re.compile(r"\A---\n(?P<body>.*?)\n---\n", re.DOTALL)
_VERSION_KEY_RE: Final = re.compile(
    r'^example_python_version:\s*"(?P<version>\d\.\d+)"\s*$', re.MULTILINE
)


class MarkerError(ValueError):
    """A Python block carries a missing or malformed marker comment."""


@dataclass(frozen=True)
class DocExample:
    """One marked Python block extracted from a reference document."""

    doc: str
    index: int
    kind: str
    version: str
    body: str


def _document_default_version(text: str) -> str:
    match = _FRONTMATTER_RE.match(text)
    if match is None:
        return DEFAULT_VERSION
    key = _VERSION_KEY_RE.search(match.group("body"))
    return DEFAULT_VERSION if key is None else key.group("version")


def parse_document(path: Path) -> list[DocExample]:
    """Return every marked Python block in *path*, in document order."""
    text = path.read_text(encoding="utf-8")
    default_version = _document_default_version(text)
    examples: list[DocExample] = []
    for index, body in enumerate(_BLOCK_RE.findall(text)):
        first_line = body.split("\n", 1)[0]
        marker = _MARKER_RE.match(first_line)
        if marker is None:
            msg = (
                f"{path.name} block {index}: first line {first_line!r} is not a valid "
                f"marker. Expected '# <kind>' with kind in {sorted(KINDS)}, "
                f"optionally followed by ' py=X.Y'."
            )
            raise MarkerError(msg)
        examples.append(
            DocExample(
                doc=path.name,
                index=index,
                kind=marker.group("kind"),
                version=marker.group("version") or default_version,
                body=body,
            )
        )
    return examples
