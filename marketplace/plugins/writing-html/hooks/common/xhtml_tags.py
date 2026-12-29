"""Read XHTML tags with their case kept, which html.parser folds."""

from __future__ import annotations

from typing import Final

RAW_TEXT: Final = frozenset({"script", "style"})

COMMENT: Final = ("<!--", "-->")
CDATA: Final = ("<![CDATA[", "]]>")


def uppercase_tags(text: str) -> list[tuple[int, str]]:
    """Return the line and name of each tag that is not lowercase."""
    return [
        (text.count("\n", 0, start) + 1, name)
        for start, name in _iter_xhtml_tags(text)
        if name != name.lower()
    ]


def _skip_section(text: str, index: int) -> int | None:
    """Return the end of the comment or CDATA section at index, if one starts there."""
    for opening, ending in (COMMENT, CDATA):
        if text.startswith(opening, index):
            return _skip_until(text, index + len(opening), ending)
    return None


def _iter_xhtml_tags(text: str) -> list[tuple[int, str]]:
    tags: list[tuple[int, str]] = []
    index = text.find("<")
    while index >= 0:
        section_end = _skip_section(text, index)
        if section_end is not None:
            index = text.find("<", section_end)
            continue
        start = index
        name, after_name, closing = _read_tag_name(text, start + 1)
        if not name:
            index = text.find("<", start + 1)
            continue
        end, self_closing = _skip_tag_body(text, after_name)
        tags.append((start, name))
        if not closing and not self_closing and name.lower() in RAW_TEXT:
            end = text.lower().find(f"</{name.lower()}", end)
        index = text.find("<", end) if end >= 0 else end
    return tags


def _skip_until(text: str, start: int, needle: str) -> int:
    end = text.find(needle, start)
    return len(text) if end < 0 else end + len(needle)


def _read_tag_name(text: str, index: int) -> tuple[str, int, bool]:
    closing = index < len(text) and text[index] == "/"
    if closing:
        index += 1
    start = index
    while index < len(text) and (
        text[index].isalnum() or text[index] in {":", ".", "-"}
    ):
        index += 1
    return text[start:index], index, closing


def _skip_tag_body(text: str, index: int) -> tuple[int, bool]:
    quote = ""
    self_closing = False
    while index < len(text):
        char = text[index]
        if quote:
            if char == quote:
                quote = ""
        elif char in {'"', "'"}:
            quote = char
        elif char == "/":
            self_closing = True
        elif char == ">":
            return index + 1, self_closing
        elif not char.isspace():
            self_closing = False
        index += 1
    return index, False
