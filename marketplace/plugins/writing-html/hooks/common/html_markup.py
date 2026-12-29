"""Check a whole document's markup against a profile."""

from __future__ import annotations

from html.parser import HTMLParser
from typing import override

from html_elements import VOID_TAGS, OpenElements
from html_rules import EPUB_PROFILE, Finding, attribute_findings, profile_findings
from xhtml_tags import uppercase_tags


class MarkupChecker(HTMLParser):
    def __init__(self, *, profile: str) -> None:
        super().__init__(convert_charrefs=True)
        self.profile: str = profile
        self.xhtml: bool = profile == EPUB_PROFILE
        self.findings: list[Finding] = []
        self.elements: OpenElements = OpenElements(xhtml=self.xhtml)
        self.ids: dict[str, int] = {}
        self.saw_html: bool = False
        self.saw_lang: bool = False
        self.saw_title: bool = False
        self.saw_xmlns_epub: bool = False
        self.saw_epub_type: bool = False
        self.title_text: str = ""
        self.in_title: bool = False

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._open(tag, attrs, closed=False)

    @override
    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._open(tag, attrs, closed=True)

    @override
    def handle_endtag(self, tag: str) -> None:
        name = tag.lower()
        if name == "title":
            self.in_title = False
        problem = self.elements.close(name)
        if problem is not None:
            self._report(self.getpos()[0], "unclosed", problem)

    @override
    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_text += data

    @override
    def close(self) -> None:
        super().close()
        for name, line in self.elements.unclosed():
            self._report(line, "unclosed", f"<{name}> is not closed")
        if not self.saw_html:
            self._report(1, "lang", "missing html element")
        elif not self.saw_lang:
            self._report(1, "lang", "html element is missing lang")
        if not self.saw_title or not self.title_text.strip():
            self._report(1, "title", "missing or empty title")
        if self.xhtml and self.saw_epub_type and not self.saw_xmlns_epub:
            self._report(1, "namespace", "epub:type requires xmlns:epub on html")

    def _report(self, line: int, code: str, message: str) -> None:
        self.findings.append(Finding(line, code, message))

    def _open(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
        *,
        closed: bool,
    ) -> None:
        name = tag.lower()
        line = self.getpos()[0]
        attr_map = {
            key.lower(): ("" if value is None else value) for key, value in attrs
        }
        self._note_document_tags(name, attr_map)
        self._note_id(attr_map.get("id"), line)
        self.findings.extend(attribute_findings(name, attr_map, line))
        if self.xhtml and name in VOID_TAGS and not closed:
            self._report(
                line, "void-close", f"<{name}> must use XML self-closing syntax"
            )
        foreign = self.elements.in_foreign()
        self.findings.extend(
            profile_findings(self.profile, name, attr_map, line, foreign=foreign)
        )
        self.elements.open(name, attr_map, line, closed=closed)

    def _note_document_tags(self, name: str, attr_map: dict[str, str]) -> None:
        if name == "html":
            self.saw_html = True
            lang = attr_map.get("lang", "").strip()
            if self.xhtml and not lang:
                lang = attr_map.get("xml:lang", "").strip()
            self.saw_lang = bool(lang)
            self.saw_xmlns_epub = "xmlns:epub" in attr_map
        if "epub:type" in attr_map:
            self.saw_epub_type = True
        if name == "title" and self.elements.in_document():
            self.saw_title = True
            self.in_title = True

    def _note_id(self, ident: str | None, line: int) -> None:
        if not ident:
            return
        previous = self.ids.get(ident)
        if previous is None:
            self.ids[ident] = line
            return
        message = f"duplicate id {ident!r} first used at line {previous}"
        self._report(line, "duplicate-id", message)


def check_markup(text: str, *, profile: str) -> list[Finding]:
    checker = MarkupChecker(profile=profile)
    checker.feed(text)
    checker.close()
    findings = list(checker.findings)
    if profile == EPUB_PROFILE:
        findings.extend(
            Finding(line, "case", f"XHTML tag {name} is not lowercase")
            for line, name in uppercase_tags(text)
        )
    return findings
