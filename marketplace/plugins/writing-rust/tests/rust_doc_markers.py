"""Parse doc-example marker comments out of a Markdown reference document.

The first line of every ```rust block declares what the block is:

    marker   := "// " kind modifier*
    modifier := " edition=" year | " slug=" slug
    kind     := "good" | "bad-gate" | "bad-behavior" | "illustrative"
    year     := "2015" | "2018" | "2021" | "2024"
    slug     := lowercase-letter ( lowercase-letter | digit | "_" )*

`edition=` and `slug=` are each optional, may appear in either order, and each
may appear at most once. A missing, unrecognized, or malformed marker is an
error, never a default, so a forgotten marker fails loudly instead of
admitting an unchecked example. That includes a malformed slug -- anything
other than a lowercase letter followed by lowercase letters, digits, and
underscores -- which is rejected the same way a bad kind is: as a marker that
fails to parse at all, naming the document and block.

A block with no `slug=` keeps the caller's index-derived crate name, so
nothing already written before `slug=` existed has to change. A block that
declares one gets a stable, position-independent crate name instead, which
matters most for a doctest: its hidden `# use <crate>::...;` import bakes the
crate name into shipped prose, and an index-derived name moves whenever an
unrelated block is inserted earlier in the same document.

Hidden setup lines
-------------------
A body line beginning with "# " is hidden setup: compiled, never rendered. This
matches rustdoc's convention so a reader does not meet four lines of imports. The
rule is deliberately narrow, because a naive "any '# '-prefixed line, anywhere in
the block, is hidden" rule is unsound: it silently swallows a genuine
"# [derive(Debug)]" attribute (valid Rust, space after the hash and all), and it
silently corrupts a block comment or raw string that happens to contain a line
starting with "# " -- turning `/*` `# a line` `*/` into `/*` `*/` with no warning.

So hiding only ever applies to a *prefix*: the run of "# "-lines starting right
after the marker line, before the first line that is not itself hidden setup.
The first line that is not hidden setup ends the prefix, whatever it is. From
that point on, a line starting with "# " is not hidden and not silently kept
either -- it is a `MarkerError` naming the document, the block index, and the
line, because a stray "# " past the setup lines means either a leftover hidden
marker (a real bug) or a genuine "# ..." Rust line (like an attribute with a
space) that must be written with the escape below instead. This is why real,
idiomatically formatted Rust never collides with the rule in practice: a block
comment or raw string is never the very first thing in a block (there is always
a real code line -- a `fn` signature, a `let`, and so on -- ahead of it), and
once nested inside that code it is indented, so it never begins with a bare "# "
at column zero.

Rustdoc's escape still applies within the prefix: a line starting with "## "
there is not hidden -- it renders as a visible line with the extra hash removed,
so a hidden-setup section can still show a literal line starting with "# ".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from pathlib import Path

DEFAULT_EDITION: Final = "2024"
EDITIONS: Final = frozenset({"2015", "2018", "2021", "2024"})
KINDS: Final = frozenset({"good", "bad-gate", "bad-behavior", "illustrative"})

_OPEN_FENCE: Final = "```rust"
_CLOSE_FENCE: Final = "```"
_MARKER_KIND_RE: Final = re.compile(
    r"^// (?P<kind>good|bad-gate|bad-behavior|illustrative)(?P<rest>.*)$"
)
_EDITION_TOKEN_RE: Final = re.compile(r"^edition=(?P<edition>2015|2018|2021|2024)$")
_SLUG_TOKEN_RE: Final = re.compile(r"^slug=(?P<slug>[a-z][a-z0-9_]*)$")
_FRONTMATTER_RE: Final = re.compile(r"\A---\n(?P<body>.*?)\n---\n", re.DOTALL)
_EDITION_KEY_RE: Final = re.compile(
    r'^example_rust_edition:\s*"(?P<edition>2015|2018|2021|2024)"\s*$', re.MULTILINE
)


class MarkerError(ValueError):
    """A Rust block carries a missing or malformed marker comment."""


@dataclass(frozen=True)
class DocExample:
    """One marked Rust block extracted from a reference document."""

    doc: str
    index: int
    kind: str
    edition: str
    body: str
    hidden: tuple[str, ...]
    slug: str | None = None


def _document_default_edition(text: str) -> str:
    match = _FRONTMATTER_RE.match(text)
    if match is None:
        return DEFAULT_EDITION
    key = _EDITION_KEY_RE.search(match.group("body"))
    return DEFAULT_EDITION if key is None else key.group("edition")


def _parse_marker_line(line: str) -> tuple[str, str | None, str | None] | None:
    """Return ``(kind, edition, slug)`` parsed from marker *line*, or ``None``.

    ``edition=`` and ``slug=`` are each optional, each may appear at most
    once, and they may appear in either order -- the grammar is not
    order-sensitive. Any other shape past the kind -- an unrecognized token, a
    duplicate modifier, a malformed year, or a malformed slug -- makes this
    return ``None``, exactly like a missing or unrecognized kind does. The
    caller turns every ``None`` into the same one `MarkerError`, so a bad slug
    is rejected the same way a bad kind is: there is no separate message
    carved out for it.
    """
    match = _MARKER_KIND_RE.match(line)
    if match is None:
        return None
    kind = match.group("kind")
    rest = match.group("rest")
    if rest == "":
        return kind, None, None
    if rest[0] != " ":
        return None
    edition: str | None = None
    slug: str | None = None
    for token in rest[1:].split(" "):
        edition_match = _EDITION_TOKEN_RE.match(token)
        slug_match = _SLUG_TOKEN_RE.match(token)
        if edition_match is not None and edition is None:
            edition = edition_match.group("edition")
        elif slug_match is not None and slug is None:
            slug = slug_match.group("slug")
        else:
            return None
    return kind, edition, slug


def _parse_block(
    doc_name: str, index: int, lines: list[str], default_edition: str
) -> DocExample:
    if not lines:
        msg = f"{doc_name} block {index}: empty block"
        raise MarkerError(msg)
    parsed = _parse_marker_line(lines[0])
    if parsed is None:
        msg = f"{doc_name} block {index}: bad or missing marker: {lines[0]!r}"
        raise MarkerError(msg)
    kind, edition, slug = parsed
    hidden: list[str] = []
    body: list[str] = []
    in_prefix = True
    for offset, line in enumerate(lines[1:], start=1):
        if in_prefix and line.startswith("## "):
            body.append(line[1:])
            in_prefix = False
        elif in_prefix and line.startswith("# "):
            hidden.append(line[2:])
        elif in_prefix:
            body.append(line)
            in_prefix = False
        elif line.startswith("# "):
            msg = (
                f"{doc_name} block {index}: line {offset}: '# ' hidden-line marker "
                f"used after visible content: {line!r}"
            )
            raise MarkerError(msg)
        else:
            body.append(line)
    return DocExample(
        doc=doc_name,
        index=index,
        kind=kind,
        edition=edition or default_edition,
        body="\n".join(body),
        hidden=tuple(hidden),
        slug=slug,
    )


def parse_document(path: Path) -> list[DocExample]:
    """Return every marked Rust block in *path*, in document order.

    Blocks are found with a line-oriented scan, not a regex, so a nested triple
    backtick -- one indented or prefixed, as inside a `///` doc comment showing a
    fenced example -- never closes the block early. An opening fence is a line
    whose stripped content is exactly "```rust"; a closing fence is a line whose
    stripped content is exactly "```". A "```rust,<info>" fence (for example
    "```rust,ignore") is rejected outright: this plugin's four marker kinds
    already cover every reason an author would reach for a fence attribute, and
    silently skipping the block is the one failure mode this contract exists to
    prevent.
    """
    text = path.read_text(encoding="utf-8")
    default_edition = _document_default_edition(text)
    lines = text.splitlines()
    examples: list[DocExample] = []
    index = 0
    i = 0
    n = len(lines)
    while i < n:
        stripped = lines[i].strip()
        if stripped == _OPEN_FENCE:
            body_lines: list[str] = []
            i += 1
            closed = False
            while i < n:
                if lines[i].strip() == _CLOSE_FENCE:
                    closed = True
                    i += 1
                    break
                body_lines.append(lines[i])
                i += 1
            if not closed:
                msg = f"{path.name} block {index}: unterminated ```rust fence"
                raise MarkerError(msg)
            examples.append(_parse_block(path.name, index, body_lines, default_edition))
            index += 1
            continue
        if stripped.startswith("```rust,"):
            msg = (
                f"{path.name} block {index}: fence carries an info-string "
                f"attribute {stripped!r}; use a marker kind instead of a fence "
                f"attribute like ',ignore'"
            )
            raise MarkerError(msg)
        i += 1
    return examples
