"""Parse doc-example marker comments out of a Markdown reference document.

The first line of every ```cpp block declares what the block is:

    marker   := "// " kind modifier*
    modifier := " std=" NN | " slug=" slug | " gate=" layer | " sanitizer=" name
    kind     := "good" | "bad-gate" | "bad-behavior" | "illustrative"
    NN       := "11" | "14" | "17" | "20" | "23" | "26"
    layer    := "compiler" | "tidy" | "format"
    name     := "asan" | "ubsan" | "tsan"
    slug     := lowercase-letter ( lowercase-letter | digit | "_" )*

Each modifier is optional, appears at most once, and may come in any order. A
missing, unrecognized, or malformed marker is an error, never a default, so a
forgotten marker fails loudly instead of admitting an unchecked example.
``bad-gate`` requires ``gate=`` because naming the layer stops a block passing
for the wrong reason. ``gate=`` is only valid on ``bad-gate`` and
``sanitizer=`` only on ``bad-behavior``, so a modifier is never silently unused.

Hidden setup lines
------------------
Rust's ``# `` prefix cannot port, because it collides with ``#include``. Here a
line beginning ``//~ `` is compiled and never rendered, and only as a prefix:
the run of such lines right after the marker. The first line that is not hidden
ends the prefix, and a ``//~ `` line after that is a `MarkerError`. ``//~~ ``
inside the prefix is the escape: a visible line with one tilde removed, so
``//~~ text`` renders as ``//~ text``. ``#include`` and every other preprocessor
line is an ordinary visible line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

DEFAULT_STD: Final = 20
STANDARDS: Final = frozenset({11, 14, 17, 20, 23, 26})
KINDS: Final = frozenset({"good", "bad-gate", "bad-behavior", "illustrative"})
GATE_LAYERS: Final = frozenset({"compiler", "tidy", "format"})
SANITIZERS: Final = frozenset({"asan", "ubsan", "tsan"})

_OPEN_FENCE: Final = "```cpp"
_CLOSE_FENCE: Final = "```"
_FENCE_FAMILY_RE: Final = re.compile(r"^```(?:cpp|c\+\+|cxx)", re.IGNORECASE)
_HIDDEN: Final = "//~ "
_ESCAPED: Final = "//~~ "
_MARKER_KIND_RE: Final = re.compile(
    r"^// (?P<kind>good|bad-gate|bad-behavior|illustrative)(?P<rest>.*)$"
)
_TOKEN_RE: Final = re.compile(r"^(?P<key>std|slug|gate|sanitizer)=(?P<value>.*)$")
_SLUG_RE: Final = re.compile(r"^[a-z][a-z0-9_]*$")
_FRONTMATTER_RE: Final = re.compile(r"\A---\n(?P<body>.*?)\n---\n", re.DOTALL)
_STD_KEY_RE: Final = re.compile(
    r'^example_cpp_std:\s*"?(?P<std>[0-9]+)"?\s*$', re.MULTILINE
)


class MarkerError(ValueError):
    """A C++ block carries a missing or malformed marker comment."""


@dataclass(frozen=True)
class DocExample:
    """One marked C++ block extracted from a reference document."""

    doc: str
    index: int
    kind: str
    std: int
    body: str
    hidden: str
    slug: str
    gate: str | None
    sanitizer: str | None


def _document_default_std(doc_name: str, text: str) -> int:
    match = _FRONTMATTER_RE.match(text)
    if match is None:
        return DEFAULT_STD
    key = _STD_KEY_RE.search(match.group("body"))
    if key is None:
        return DEFAULT_STD
    std = int(key.group("std"))
    if std not in STANDARDS:
        msg = f"{doc_name}: example_cpp_std {std} is not one of {sorted(STANDARDS)}"
        raise MarkerError(msg)
    return std


def _fail(where: str, detail: str) -> MarkerError:
    return MarkerError(f"{where}: {detail}")


@dataclass(frozen=True)
class _Marker:
    kind: str
    std: int | None
    slug: str | None
    gate: str | None
    sanitizer: str | None


def _parse_marker_line(where: str, line: str) -> _Marker:
    """Parse marker *line*, or raise `MarkerError` naming *where* and the cause."""
    match = _MARKER_KIND_RE.match(line)
    if match is None:
        raise _fail(where, f"bad or missing marker: {line!r}")
    values = _modifiers(where, line, match.group("rest"))
    marker = _Marker(
        kind=match.group("kind"),
        std=_checked_std(where, values.get("std")),
        slug=values.get("slug"),
        gate=values.get("gate"),
        sanitizer=values.get("sanitizer"),
    )
    problem = _marker_problem(marker)
    if problem is not None:
        raise _fail(where, problem)
    return marker


def _modifiers(where: str, line: str, rest: str) -> dict[str, str]:
    """Read the ` key=value` tokens that follow the marker kind."""
    values: dict[str, str] = {}
    if not rest:
        return values
    if rest[0] != " ":
        raise _fail(where, f"bad or missing marker: {line!r}")
    for token in rest[1:].split(" "):
        match = _TOKEN_RE.match(token)
        if match is None:
            raise _fail(where, f"unrecognized marker token {token!r} in {line!r}")
        key = match.group("key")
        if key in values:
            raise _fail(where, f"duplicate modifier {key}= in {line!r}")
        values[key] = match.group("value")
    return values


def _marker_problem(marker: _Marker) -> str | None:
    """Return the first thing wrong with the marker's modifiers, or None."""
    slug, gate, sanitizer = marker.slug, marker.gate, marker.sanitizer
    problems = (
        (slug is not None and not _SLUG_RE.match(slug), f"malformed slug {slug!r}"),
        (
            gate is not None and gate not in GATE_LAYERS,
            f"gate={gate} is not one of {sorted(GATE_LAYERS)}",
        ),
        (
            sanitizer is not None and sanitizer not in SANITIZERS,
            f"sanitizer={sanitizer} is not one of {sorted(SANITIZERS)}",
        ),
        (
            marker.kind == "bad-gate" and gate is None,
            "bad-gate requires gate=compiler|tidy|format",
        ),
        (
            gate is not None and marker.kind != "bad-gate",
            "gate= is only valid on bad-gate",
        ),
        (
            sanitizer is not None and marker.kind != "bad-behavior",
            "sanitizer= is only valid on bad-behavior",
        ),
    )
    return next((detail for wrong, detail in problems if wrong), None)


def _checked_std(where: str, raw: str | None) -> int | None:
    if raw is None:
        return None
    if not raw.isdigit() or int(raw) not in STANDARDS or len(raw) != 2:
        raise _fail(where, f"std={raw} is not one of {sorted(STANDARDS)}")
    return int(raw)


def _default_slug(doc_name: str, index: int) -> str:
    stem = re.sub(r"[^a-z0-9_]", "_", doc_name.removesuffix(".md").lower())
    return f"{stem}_{index}" if stem[:1].isalpha() else f"doc_{stem}_{index}"


def _parse_block(
    doc_name: str, index: int, lines: list[str], default_std: int
) -> DocExample:
    where = f"{doc_name} block {index}"
    if not lines:
        raise _fail(where, "empty block")
    marker = _parse_marker_line(where, lines[0])
    hidden: list[str] = []
    body: list[str] = []
    in_prefix = True
    for offset, line in enumerate(lines[1:], start=1):
        if in_prefix and line.startswith(_ESCAPED):
            body.append(_HIDDEN[:-1] + line[len(_ESCAPED) - 1 :])
            in_prefix = False
        elif in_prefix and line.startswith(_HIDDEN):
            hidden.append(line[len(_HIDDEN) :])
        elif in_prefix:
            body.append(line)
            in_prefix = False
        elif line.startswith(_HIDDEN):
            raise _fail(
                where,
                f"line {offset}: '//~ ' hidden-line marker used after visible "
                f"content: {line!r}",
            )
        else:
            body.append(line)
    return DocExample(
        doc=doc_name,
        index=index,
        kind=marker.kind,
        std=marker.std if marker.std is not None else default_std,
        body="\n".join(body),
        hidden="\n".join(hidden),
        slug=marker.slug or _default_slug(doc_name, index),
        gate=marker.gate,
        sanitizer=marker.sanitizer,
    )


def _cpp_blocks(doc_name: str, lines: list[str]) -> Iterator[list[str]]:
    """Yield the lines inside each ```cpp fence, rejecting any other C++ fence."""
    block: list[str] | None = None
    count = 0
    for line in lines:
        stripped = line.strip()
        if block is not None:
            if stripped == _CLOSE_FENCE:
                yield block
                block = None
                count += 1
            else:
                block.append(line)
        elif stripped == _OPEN_FENCE:
            block = []
        elif _FENCE_FAMILY_RE.match(stripped):
            raise _fail(
                f"{doc_name} block {count}",
                f"fence {stripped!r} is not exactly ```cpp; use a marker kind "
                f"instead of a fence attribute",
            )
    if block is not None:
        raise _fail(f"{doc_name} block {count}", "unterminated ```cpp fence")


def parse_document(path: Path) -> list[DocExample]:
    """Return every marked C++ block in *path*, in document order.

    Blocks are found with a line-oriented scan, not a regex. An opening fence is
    a line whose stripped content is exactly "```cpp"; a closing fence is a line
    whose stripped content is exactly "```". Any other C++-family info string
    ("```c++", "```cpp,ignore", "```cpp title=x") is rejected outright: the four
    marker kinds already cover every reason to reach for a fence attribute, and
    silently skipping a block is the failure this contract exists to prevent.
    A slug used twice in one document is also an error, since the runner names
    the source file after it.
    """
    text = path.read_text(encoding="utf-8")
    default_std = _document_default_std(path.name, text)
    examples = [
        _parse_block(path.name, index, block, default_std)
        for index, block in enumerate(_cpp_blocks(path.name, text.splitlines()))
    ]
    seen: set[str] = set()
    for example in examples:
        if example.slug in seen:
            raise _fail(
                f"{path.name} block {example.index}", f"duplicate slug {example.slug!r}"
            )
        seen.add(example.slug)
    return examples
