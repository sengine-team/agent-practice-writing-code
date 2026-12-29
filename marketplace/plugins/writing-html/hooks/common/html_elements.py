"""The open elements of an HTML document, and which tags close them."""

from __future__ import annotations

from typing import Final

VOID_TAGS: Final = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)
OPTIONAL_HTML5_ENDS: Final = frozenset(
    {
        "html",
        "head",
        "body",
        "p",
        "li",
        "dt",
        "dd",
        "option",
        "optgroup",
        "colgroup",
        "rt",
        "rp",
        "rb",
        "rtc",
        "thead",
        "tbody",
        "tfoot",
        "tr",
        "td",
        "th",
    }
)
P_CLOSERS: Final = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "body",
        "div",
        "dl",
        "fieldset",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hgroup",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "ul",
    }
)
IMPLIED_CLOSE: Final = {
    "li": frozenset({"li"}),
    "dt": frozenset({"dt", "dd"}),
    "dd": frozenset({"dt", "dd"}),
    "option": frozenset({"option"}),
    "optgroup": frozenset({"option", "optgroup"}),
    "colgroup": frozenset({"colgroup"}),
    "rt": frozenset({"rt", "rp"}),
    "rp": frozenset({"rt", "rp"}),
    "rb": frozenset({"rb", "rt", "rp", "rtc"}),
    "rtc": frozenset({"rb", "rt", "rp", "rtc"}),
    "tr": frozenset({"tr", "td", "th"}),
    "td": frozenset({"td", "th"}),
    "th": frozenset({"td", "th"}),
    "thead": frozenset({"thead", "tbody", "tfoot", "tr", "td", "th"}),
    "tbody": frozenset({"thead", "tbody", "tfoot", "tr", "td", "th"}),
    "tfoot": frozenset({"thead", "tbody", "tfoot", "tr", "td", "th"}),
    "head": frozenset({"head"}),
}
FOREIGN_BREAKOUT: Final = frozenset(
    {
        "b",
        "big",
        "blockquote",
        "body",
        "br",
        "center",
        "code",
        "dd",
        "div",
        "dl",
        "dt",
        "em",
        "embed",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "head",
        "hr",
        "i",
        "img",
        "li",
        "listing",
        "menu",
        "meta",
        "nobr",
        "ol",
        "p",
        "pre",
        "ruby",
        "s",
        "small",
        "span",
        "strong",
        "strike",
        "sub",
        "sup",
        "table",
        "tt",
        "u",
        "ul",
        "var",
    }
)
FOREIGN_ROOTS: Final = frozenset({"svg", "math"})
SVG_HTML_PARENTS: Final = frozenset({"foreignobject", "desc", "title"})
MATHML_TEXT_PARENTS: Final = frozenset({"mtext", "mi", "mo", "mn", "ms"})
HTML_ANNOTATIONS: Final = frozenset({"text/html", "application/xhtml+xml"})


class OpenElements:
    """The elements still open, each with the line that opened it."""

    def __init__(self, *, xhtml: bool) -> None:
        self.xhtml: bool = xhtml
        self.stack: list[tuple[str, int]] = []
        self.annotation_html: list[bool] = []

    def open(
        self, name: str, attrs: dict[str, str], line: int, *, closed: bool
    ) -> None:
        """Open an element, unless it is void or closes itself."""
        if name == "annotation-xml":
            encoding = attrs.get("encoding", "").strip().lower()
            self.annotation_html.append(encoding in HTML_ANNOTATIONS)
        if name in VOID_TAGS or (closed and self._closes_itself(name)):
            return
        if not self.xhtml:
            self._implied_close(name)
        self.stack.append((name, line))

    def close(self, name: str) -> str | None:
        """Close an element; return what is wrong when it is not the innermost one."""
        if name == "annotation-xml" and self.annotation_html:
            self.annotation_html.pop()
        if name in VOID_TAGS:
            return None
        if not self.xhtml:
            self._pop_optional_until(name)
        if not self.stack:
            return f"unexpected </{name}>"
        open_name, open_line = self.stack[-1]
        if open_name == name:
            self.stack.pop()
            return None
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == name:
                del self.stack[index:]
                break
        return f"</{name}> does not match <{open_name}> opened at line {open_line}"

    def unclosed(self) -> list[tuple[str, int]]:
        return [
            (name, line)
            for name, line in self.stack
            if self.xhtml or name not in OPTIONAL_HTML5_ENDS
        ]

    def names(self) -> list[str]:
        return [name for name, _line in self.stack]

    def in_foreign(self) -> bool:
        return not FOREIGN_ROOTS.isdisjoint(self.names())

    def in_document(self) -> bool:
        """Whether a title here names the document, not a drawing or a template."""
        return not self.in_foreign() and "template" not in self.names()

    def _closes_itself(self, name: str) -> bool:
        if self.xhtml or name in FOREIGN_ROOTS:
            return True
        return name not in FOREIGN_BREAKOUT and self._foreign_self_close()

    def _pop_optional_until(self, name: str) -> None:
        while (
            self.stack
            and self.stack[-1][0] != name
            and self.stack[-1][0] in OPTIONAL_HTML5_ENDS
        ):
            self.stack.pop()

    def _implied_close(self, name: str) -> None:
        closers = set(IMPLIED_CLOSE.get(name, ()))
        if name in P_CLOSERS:
            closers.add("p")
        if name == "body":
            closers.update(OPTIONAL_HTML5_ENDS - {"html", "body"})
        while self.stack and self.stack[-1][0] in closers:
            self.stack.pop()

    def _foreign_self_close(self) -> bool:
        """Whether /> closes an element here, as it does inside SVG and MathML."""
        names = self.names()
        foreign_at = max(
            (at for at, name in enumerate(names) if name in FOREIGN_ROOTS), default=-1
        )
        if foreign_at < 0:
            return False
        svg = names[foreign_at] == "svg"
        html_parents = SVG_HTML_PARENTS if svg else MATHML_TEXT_PARENTS
        if not html_parents.isdisjoint(names[foreign_at + 1 :]):
            return False
        return not (self.annotation_html and self.annotation_html[-1])
