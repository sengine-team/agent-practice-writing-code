"""Zero-dependency HTML5/XHTML fast checker for the PostToolUse hook."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING, Final, override

if TYPE_CHECKING:
    from collections.abc import Sequence

OWNED_SUFFIXES: Final = frozenset({".html", ".htm", ".xhtml"})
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
PATH_KEYS: Final = ("file_path", "filePath", "path", "targetFile", "target_file")
RAW_TEXT: Final = frozenset({"script", "style"})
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
PATCH_KEYS: Final = ("patch", "input", "command", "diff", "content")


@dataclass(frozen=True, slots=True)
class Finding:
    line: int
    code: str
    message: str

    def render(self) -> str:
        return f"{self.line}: {self.code}: {self.message}"


class MarkupChecker(HTMLParser):
    def __init__(self, *, xhtml: bool) -> None:
        super().__init__(convert_charrefs=True)
        self.xhtml: bool = xhtml
        self.findings: list[Finding] = []
        self.stack: list[tuple[str, int]] = []
        self.ids: dict[str, int] = {}
        self.saw_html: bool = False
        self.saw_lang: bool = False
        self.saw_title: bool = False
        self.title_text: str = ""
        self.in_title: bool = False
        self.annotation_html: list[bool] = []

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
        if name == "annotation-xml" and self.annotation_html:
            self.annotation_html.pop()
        if name in VOID_TAGS:
            return
        if not self.xhtml:
            self._pop_optional_until(name)
        if not self.stack:
            self.findings.append(
                Finding(self.getpos()[0], "unclosed", f"unexpected </{name}>")
            )
            return
        open_name, open_line = self.stack[-1]
        if open_name == name:
            self.stack.pop()
            return
        self.findings.append(
            Finding(
                self.getpos()[0],
                "unclosed",
                f"</{name}> does not match <{open_name}> opened at line {open_line}",
            )
        )
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == name:
                del self.stack[index:]
                return

    @override
    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_text += data

    @override
    def close(self) -> None:
        super().close()
        leftover = [
            (name, line)
            for name, line in self.stack
            if self.xhtml or name not in OPTIONAL_HTML5_ENDS
        ]
        for name, line in leftover:
            self.findings.append(Finding(line, "unclosed", f"<{name}> is not closed"))
        if not self.saw_html:
            self.findings.append(Finding(1, "lang", "missing html element"))
        elif not self.saw_lang:
            self.findings.append(Finding(1, "lang", "html element is missing lang"))
        if not self.saw_title or not self.title_text.strip():
            self.findings.append(Finding(1, "title", "missing or empty title"))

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
        self._note_img_alt(name, attr_map, line)
        self._note_xss(attr_map, line)
        self._note_refresh(name, attr_map, line)
        if name == "annotation-xml":
            encoding = attr_map.get("encoding", "").strip().lower()
            self.annotation_html.append(
                encoding in {"text/html", "application/xhtml+xml"}
            )
        if (
            name in VOID_TAGS
            or (closed and self.xhtml)
            or (closed and name in {"svg", "math"})
            or (closed and name not in FOREIGN_BREAKOUT and self._foreign_self_close())
        ):
            return
        self._implied_close(name)
        self.stack.append((name, line))

    def _pop_optional_until(self, name: str) -> None:
        while (
            self.stack
            and self.stack[-1][0] != name
            and self.stack[-1][0] in OPTIONAL_HTML5_ENDS
        ):
            self.stack.pop()

    def _implied_close(self, name: str) -> None:
        if self.xhtml:
            return
        closers = set(IMPLIED_CLOSE.get(name, ()))
        if name in P_CLOSERS:
            closers.add("p")
        if name == "body":
            closers.update(OPTIONAL_HTML5_ENDS - {"html", "body"})
        while self.stack and self.stack[-1][0] in closers:
            self.stack.pop()

    def _note_document_tags(self, name: str, attr_map: dict[str, str]) -> None:
        if name == "html":
            self.saw_html = True
            lang = attr_map.get("lang", "").strip()
            if self.xhtml and not lang:
                lang = attr_map.get("xml:lang", "").strip()
            self.saw_lang = bool(lang)
        if name == "title" and self._document_title():
            self.saw_title = True
            self.in_title = True

    def _document_title(self) -> bool:
        names = {item[0] for item in self.stack}
        return names.isdisjoint({"svg", "math", "template"})

    def _foreign_self_close(self) -> bool:
        names = [item[0] for item in self.stack]
        svg_at = max((i for i, name in enumerate(names) if name == "svg"), default=-1)
        math_at = max((i for i, name in enumerate(names) if name == "math"), default=-1)
        foreign_at = max(svg_at, math_at)
        if foreign_at < 0:
            return False
        integration = (
            {"foreignobject", "desc", "title"}
            if svg_at > math_at
            else {"mtext", "mi", "mo", "mn", "ms"}
        )
        if any(name in integration for name in names[foreign_at + 1 :]):
            return False
        return not (self.annotation_html and self.annotation_html[-1])

    def _note_id(self, ident: str | None, line: int) -> None:
        if not ident:
            return
        previous = self.ids.get(ident)
        if previous is None:
            self.ids[ident] = line
            return
        self.findings.append(
            Finding(
                line,
                "duplicate-id",
                f"duplicate id {ident!r} first used at line {previous}",
            )
        )

    def _note_img_alt(self, name: str, attr_map: dict[str, str], line: int) -> None:
        if name == "img" and "alt" not in attr_map:
            self.findings.append(Finding(line, "alt", "img is missing alt"))

    def _note_xss(self, attr_map: dict[str, str], line: int) -> None:
        for key, value in attr_map.items():
            if key.startswith("on") and len(key) > 2:
                self.findings.append(
                    Finding(line, "xss", f"inline event handler {key}")
                )
            if key in URL_ATTRS and _javascript_attr(key, value):
                self.findings.append(
                    Finding(line, "xss", f"{key} uses a javascript: URL")
                )

    def _note_refresh(self, name: str, attr_map: dict[str, str], line: int) -> None:
        if name != "meta":
            return
        if attr_map.get("http-equiv", "").strip().lower() != "refresh":
            return
        compact = "".join(attr_map.get("content", "").split()).lower()
        if "javascript:" in compact:
            self.findings.append(
                Finding(line, "xss", "meta refresh uses a javascript: URL")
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


def check_markup(text: str, *, xhtml: bool) -> list[Finding]:
    checker = MarkupChecker(xhtml=xhtml)
    checker.feed(text)
    checker.close()
    findings = list(checker.findings)
    if xhtml:
        findings.extend(_xhtml_case_findings(text))
    return findings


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


def _iter_xhtml_tags(text: str) -> list[tuple[int, str]]:
    tags: list[tuple[int, str]] = []
    index = 0
    length = len(text)
    while index < length:
        if text.startswith("<!--", index):
            index = _skip_until(text, index + 4, "-->")
            continue
        if text.startswith("<![CDATA[", index):
            index = _skip_until(text, index + 9, "]]>")
            continue
        if text[index] != "<":
            index += 1
            continue
        start = index
        name, index, closing = _read_tag_name(text, index + 1)
        if not name:
            index = start + 1
            continue
        index, self_closing = _skip_tag_body(text, index)
        tags.append((start, name))
        if not closing and not self_closing and name.lower() in RAW_TEXT:
            close = f"</{name.lower()}"
            found = text.lower().find(close, index)
            index = length if found < 0 else found
    return tags


def _xhtml_case_findings(text: str) -> list[Finding]:
    findings: list[Finding] = []
    for start, name in _iter_xhtml_tags(text):
        if name != name.lower():
            line = text.count("\n", 0, start) + 1
            findings.append(Finding(line, "case", f"XHTML tag {name} is not lowercase"))
    return findings


def check_path(path: Path) -> list[Finding]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return [Finding(1, "encoding", "file is not valid UTF-8")]
    except OSError as exc:
        return [Finding(1, "read", str(exc))]
    return check_markup(text, xhtml=path.suffix.lower() == ".xhtml")


def _owned(path: Path) -> bool:
    return path.suffix.lower() in OWNED_SUFFIXES


def _object_dict(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return None
    parsed: dict[str, object] = {}
    raw_keys: list[object] = [*value]
    for key in raw_keys:
        if not isinstance(key, str):
            return None
        parsed[key] = value[key]
    return parsed


def _event_path(payload: object) -> Path | None:
    event = _object_dict(payload)
    if event is None:
        return None
    tool_input = _object_dict(event.get("tool_input", event.get("toolInput")))
    if tool_input is None:
        return None
    raw = _first_str(tool_input, PATH_KEYS)
    if raw is not None:
        return Path(raw)
    patch = _first_str(tool_input, PATCH_KEYS)
    if patch is None:
        return None
    return _patch_path(patch)


def _first_str(mapping: dict[str, object], keys: Sequence[str]) -> str | None:
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _patch_path(patch: str) -> Path | None:
    for line in patch.splitlines():
        if line.startswith(("*** Update File:", "*** Add File:")):
            candidate = line.split(":", 1)[1].strip()
            if candidate:
                return Path(candidate)
    return None


def _emit_advisory(path: Path, findings: list[Finding], extra: str) -> None:
    lines = [f"writing-html advisory for {path}:"]
    lines.extend(finding.render() for finding in findings)
    if extra:
        lines.append(extra)
    lines.append("Hooks are advisory and never establish DONE.")
    message = "\n".join(lines)
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": message,
            }
        },
        sys.stdout,
    )
    sys.stdout.write("\n")


def run_hook() -> int:
    try:
        payload: object = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    path = _event_path(payload)
    if path is None or not _owned(path) or not path.is_file():
        return 0
    findings = check_path(path)
    extra = ""
    if path.suffix.lower() == ".xhtml":
        extra = _xmllint(path)
    if findings or extra:
        _emit_advisory(path, findings, extra)
    return 0


def _xmllint(path: Path) -> str:
    binary = shutil.which("xmllint")
    if binary is None:
        return "xmllint is missing; XHTML well-formedness was not checked"
    result = subprocess.run(
        [binary, "--noout", "--nonet", str(path)],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        return ""
    detail = (result.stderr or result.stdout).strip()
    return f"xmllint: {detail}" if detail else "xmllint: XHTML is not well-formed"


def _check_file(path: Path, *, measure: bool) -> int:
    if not path.is_file():
        sys.stderr.write(f"html_fast_check.py: missing file {path}\n")
        return 2
    started = time.perf_counter()
    findings = check_path(path)
    elapsed_ms = (time.perf_counter() - started) * 1000
    for finding in findings:
        sys.stdout.write(f"{path}:{finding.render()}\n")
    if measure:
        sys.stderr.write(f"{elapsed_ms:.3f}\n")
    if elapsed_ms > 40:
        sys.stderr.write(f"html_fast_check.py: {elapsed_ms:.1f}ms exceeds 40ms\n")
    return 1 if findings else 0


def main(argv: Sequence[str]) -> int:
    if argv[1:] == ["--post-hook"]:
        return run_hook()
    if len(argv) == 3 and argv[1] == "--measure":
        return _check_file(Path(argv[2]), measure=True)
    if len(argv) != 2:
        sys.stderr.write(
            "usage: html_fast_check.py FILE | --measure FILE | --post-hook\n"
        )
        return 2
    return _check_file(Path(argv[1]), measure=False)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
