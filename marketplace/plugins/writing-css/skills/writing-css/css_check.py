"""Fast stdlib CSS checks for the after-edit hook and the gate fallback."""

from __future__ import annotations

import re
from dataclasses import dataclass

_VAR = re.compile(r"var\(", re.IGNORECASE)
_IMPORTANT = re.compile(r"!important\b", re.IGNORECASE)
_VH = re.compile(r"\d*\.?\d+(vh|vw|dvh|dvw|svh|svw|lvh|lvw)\b", re.IGNORECASE)
_FIXED = re.compile(r"\bposition\s*:\s*(fixed|sticky)\b", re.IGNORECASE)
_PRINT = re.compile(r"@media[^{]*\bprint\b", re.IGNORECASE)
_PAGE = re.compile(r"@page\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Finding:
    code: str
    line: int
    message: str


def check_text(text: str, *, profile: str) -> list[Finding]:
    cleaned = _strip_comments_and_strings(text)
    findings: list[Finding] = []
    findings.extend(_important(cleaned))
    findings.extend(_duplicates(cleaned))
    findings.extend(_broken_vars(cleaned))
    family = _family(profile)
    if family == "epub":
        findings.extend(_epub(cleaned))
    if family == "print":
        findings.extend(_print_profile(cleaned))
    return findings


def _family(profile: str) -> str:
    value = profile.strip().lower()
    if value in {"epub", "epub-standard-ebooks"}:
        return "epub"
    if value in {"print", "print-static", "print/static"}:
        return "print"
    return "web"


def _strip_comments_and_strings(text: str) -> str:
    out: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            chunk = text[index:] if end < 0 else text[index : end + 2]
            out.append("".join("\n" if char == "\n" else " " for char in chunk))
            index = length if end < 0 else end + 2
            continue
        char = text[index]
        if char in {"'", '"'}:
            cursor = index + 1
            while cursor < length:
                if text[cursor] == "\\":
                    cursor += 2
                    continue
                if text[cursor] == char:
                    cursor += 1
                    break
                cursor += 1
            chunk = text[index:cursor]
            out.append("".join("\n" if item == "\n" else " " for item in chunk))
            index = cursor
            continue
        out.append(char)
        index += 1
    return "".join(out)


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _important(text: str) -> list[Finding]:
    return [
        Finding("important", _line_of(text, match.start()), "avoid !important")
        for match in _IMPORTANT.finditer(text)
    ]


def _broken_vars(text: str) -> list[Finding]:
    findings: list[Finding] = []
    for match in _VAR.finditer(text):
        start = match.end()
        depth = 1
        index = start
        while index < len(text) and depth:
            char = text[index]
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            index += 1
        if depth != 0:
            findings.append(
                Finding("var", _line_of(text, match.start()), "unclosed var()")
            )
            continue
        inner = text[start : index - 1].strip()
        name = inner.split(",", 1)[0].strip()
        if not name.startswith("--") or name == "--":
            findings.append(
                Finding("var", _line_of(text, match.start()), "broken var() name")
            )
    return findings


def _duplicates(text: str) -> list[Finding]:
    findings: list[Finding] = []
    for block, offset in _blocks(text):
        seen: dict[str, int] = {}
        own = _own_declarations(block)
        for raw, rel in own:
            if ":" not in raw:
                continue
            name = raw.split(":", 1)[0].strip().lower()
            if not name or name.startswith("@"):
                continue
            line = _line_of(text, offset + rel)
            if name in seen:
                findings.append(
                    Finding("duplicate", line, f"duplicate property {name}")
                )
            else:
                seen[name] = line
    return findings


def _own_declarations(block: str) -> list[tuple[str, int]]:
    items: list[tuple[str, int]] = []
    depth = 0
    start = 0
    for index, char in enumerate(block):
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(depth - 1, 0)
        elif char == ";" and depth == 0:
            items.append((block[start:index], start))
            start = index + 1
    tail = block[start:]
    if tail.strip():
        items.append((tail, start))
    return items


def _blocks(text: str) -> list[tuple[str, int]]:
    blocks: list[tuple[str, int]] = []
    starts: list[int] = []
    for index, char in enumerate(text):
        if char == "{":
            starts.append(index + 1)
        elif char == "}" and starts:
            start = starts.pop()
            blocks.append((text[start:index], start))
    return blocks


def _epub(text: str) -> list[Finding]:
    findings = [
        Finding("epub-fixed", _line_of(text, match.start()), "EPUB cannot use fixed")
        for match in _FIXED.finditer(text)
    ]
    findings.extend(
        Finding("epub-vh", _line_of(text, match.start()), "EPUB viewport unit")
        for match in _VH.finditer(text)
    )
    return findings


def _print_profile(text: str) -> list[Finding]:
    findings: list[Finding] = []
    if _PRINT.search(text) and _PAGE.search(text) is None:
        findings.append(Finding("print-page", 1, "print CSS needs an @page rule"))
    findings.extend(
        Finding("print-vh", _line_of(text, match.start()), "print viewport unit")
        for match in _VH.finditer(text)
    )
    return findings
