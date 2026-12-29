"""Checks on one start tag: its attributes, and what its profile allows."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Iterator

EPUB_PROFILE: Final = "epub-xhtml5-se"
WEB_PROFILE: Final = "web-html5"
UTILITY_CLASS: Final = re.compile(
    r"^(?:[a-z0-9-]+:)*(?:"
    r"flex|inline-flex|grid|inline-grid|container-fluid|d-flex|d-none|"
    r"(?:p|px|py|pt|pr|pb|pl|m|mx|my|mt|mr|mb|ml|"
    r"gap|space-x|space-y|w|h|min-w|min-h|max-w|max-h|"
    r"text|bg|font|leading|tracking|rounded|shadow|border|"
    r"opacity|z|inset|top|right|bottom|left|items|justify|"
    r"content|self|place|col|row)-[\w./\[\]%-]+)$"
)
URL_ATTRS: Final = frozenset(
    {
        "href",
        "src",
        "srcset",
        "imagesrcset",
        "ping",
        "action",
        "formaction",
        "poster",
        "cite",
        "data",
        "xlink:href",
    }
)


@dataclass(frozen=True, slots=True)
class Finding:
    line: int
    code: str
    message: str

    def render(self) -> str:
        return f"{self.line}: {self.code}: {self.message}"


def attribute_findings(
    name: str, attrs: dict[str, str], line: int
) -> Iterator[Finding]:
    """Report a missing alt text and every way the tag can run a script."""
    if name == "img" and "alt" not in attrs:
        yield Finding(line, "alt", "img is missing alt")
    for key, value in attrs.items():
        if key.startswith("on") and len(key) > 2:
            yield Finding(line, "xss", f"inline event handler {key}")
        if key in URL_ATTRS and _javascript_attr(key, value):
            yield Finding(line, "xss", f"{key} uses a javascript: URL")
    if name == "meta" and _refreshes_to_script(attrs):
        yield Finding(line, "xss", "meta refresh uses a javascript: URL")


def profile_findings(
    profile: str, name: str, attrs: dict[str, str], line: int, *, foreign: bool
) -> Iterator[Finding]:
    """Report what EPUB and static pages forbid; web pages allow all of it."""
    if profile == WEB_PROFILE:
        return
    if name == "script":
        yield Finding(line, "script", f"{profile} forbids script")
    if "-" in name and name != "annotation-xml" and not foreign:
        yield Finding(
            line, "component", f"custom element <{name}> is outside {profile}"
        )
    token = _utility_token(attrs.get("class", ""))
    if token is not None:
        yield Finding(
            line, "utility-class", f"utility class {token!r} fights {profile}"
        )


def _is_javascript_url(value: str) -> bool:
    compact = "".join(value.split()).lower()
    return compact.startswith("javascript:")


def _javascript_attr(key: str, value: str) -> bool:
    if key in {"srcset", "imagesrcset"}:
        for candidate in value.split(","):
            url = candidate.strip().split(" ", 1)[0]
            if url and _is_javascript_url(url):
                return True
        return False
    if key == "ping":
        return any(_is_javascript_url(part) for part in value.split() if part)
    return _is_javascript_url(value)


def _refreshes_to_script(attrs: dict[str, str]) -> bool:
    if attrs.get("http-equiv", "").strip().lower() != "refresh":
        return False
    return "javascript:" in "".join(attrs.get("content", "").split()).lower()


def _utility_token(classes: str) -> str | None:
    for token in classes.split():
        if UTILITY_CLASS.fullmatch(token):
            return token
    return None
