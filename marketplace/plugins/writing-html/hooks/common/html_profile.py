"""Choose the markup profile for a file or a project."""

from __future__ import annotations

from html.parser import HTMLParser
from typing import TYPE_CHECKING, Final, override

from html_settings import configured_profile, normalize_profile

if TYPE_CHECKING:
    from pathlib import Path

EPUB_PATH_PARTS: Final = frozenset({"epub", "standard-ebooks", "standardebooks"})
STATIC_PATH_PARTS: Final = frozenset({"static-docs", "documentation"})
SKIPPED_FOLDERS: Final = frozenset(
    {".git", ".hg", ".svn", "node_modules", ".venv", "dist"}
)


def detect_profile(path: Path, text: str, explicit: str | None = None) -> str:
    chosen = _chosen_profile(path, explicit)
    if chosen is not None:
        return chosen
    if path.suffix.lower() == ".xhtml" or markup_has_epub(text) or nearby_se_css(path):
        return "epub-xhtml5-se"
    return _path_profile(path) or "web-html5"


def detect_root_profile(root: Path, explicit: str | None = None) -> str:
    chosen = _chosen_profile(root, explicit)
    if chosen is not None:
        return chosen
    if nearby_se_css(root / "index.xhtml") or (root / "se.css").is_file():
        return "epub-xhtml5-se"
    by_path = _path_profile(root)
    if by_path != "epub-xhtml5-se" and _root_has_epub_markup(root):
        return "epub-xhtml5-se"
    return by_path or "web-html5"


def _chosen_profile(path: Path, explicit: str | None) -> str | None:
    """Return the profile named on the command line or in html-conventions.toml."""
    return normalize_profile(explicit) if explicit else configured_profile(path)


def _path_profile(path: Path) -> str | None:
    parts = {part.lower() for part in path.resolve().parts}
    if parts & EPUB_PATH_PARTS:
        return "epub-xhtml5-se"
    return "static-docs" if parts & STATIC_PATH_PARTS else None


def _root_has_epub_markup(root: Path) -> bool:
    try:
        paths = root.rglob("*")
    except OSError:
        return False
    return any(_marks_epub(path) for path in paths if _kept(path, root))


def _kept(path: Path, root: Path) -> bool:
    return SKIPPED_FOLDERS.isdisjoint(path.relative_to(root).parts)


def _marks_epub(path: Path) -> bool:
    suffix = path.suffix.lower()
    if path.name == "se.css" or suffix == ".xhtml":
        return path.is_file()
    if suffix not in {".html", ".htm"} or not path.is_file():
        return False
    try:
        return markup_has_epub(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return False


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


def nearby_se_css(path: Path) -> bool:
    folder = path if path.is_dir() else path.parent
    candidates = (
        folder / "se.css",
        folder.parent / "se.css",
        folder.parent / "css" / "se.css",
        folder.parent.parent / "css" / "se.css",
    )
    return any(candidate.is_file() for candidate in candidates)
