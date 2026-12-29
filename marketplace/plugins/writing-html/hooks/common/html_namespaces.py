"""Read a document's start tags for the namespaces that mark it as XML or EPUB."""

from __future__ import annotations

from html.parser import HTMLParser
from typing import TYPE_CHECKING, override

if TYPE_CHECKING:
    from pathlib import Path

Attrs = list[tuple[str, str | None]]


class _StartTags(HTMLParser):
    """Collect every start tag with its attributes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, Attrs]] = []

    @override
    def handle_starttag(self, tag: str, attrs: Attrs) -> None:
        self.tags.append((tag, attrs))


def _start_tags(text: str) -> list[tuple[str, Attrs]]:
    reader = _StartTags()
    reader.feed(text)
    reader.close()
    return reader.tags


def markup_has_epub(text: str) -> bool:
    return any(
        _is_epub_attribute(key.lower(), value)
        for _tag, attrs in _start_tags(text)
        for key, value in attrs
    )


def _is_epub_attribute(name: str, value: str | None) -> bool:
    if name in {"xmlns:epub", "epub:type"}:
        return True
    namespace = name == "xmlns" or name.startswith("xmlns:")
    return namespace and "idpf.org/2007/ops" in (value or "").lower()


def xml_document(path: Path, text: str) -> bool:
    if path.suffix.lower() == ".xhtml" or text.lstrip().startswith("<?xml"):
        return True
    return any(
        key.lower() == "xmlns"
        and (value or "").strip() == "http://www.w3.org/1999/xhtml"
        for tag, attrs in _start_tags(text)
        if tag.lower() == "html"
        for key, value in attrs
    )
