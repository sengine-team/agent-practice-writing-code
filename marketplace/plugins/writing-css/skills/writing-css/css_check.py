"""Fast stdlib CSS checks for the after-edit hook and the gate fallback."""

from __future__ import annotations

import re
from dataclasses import dataclass

from css_scan import (
    blank_comments_and_strings,
    blocks,
    closing_parenthesis,
    line_of,
    own_declarations,
)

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
    cleaned = blank_comments_and_strings(text)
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


def _important(text: str) -> list[Finding]:
    return [
        Finding("important", line_of(text, match.start()), "avoid !important")
        for match in _IMPORTANT.finditer(text)
    ]


def _broken_vars(text: str) -> list[Finding]:
    findings: list[Finding] = []
    for match in _VAR.finditer(text):
        end = closing_parenthesis(text, match.end())
        if end is None:
            problem = "unclosed var()"
        elif _is_custom_property(text[match.end() : end].split(",", 1)[0].strip()):
            continue
        else:
            problem = "broken var() name"
        findings.append(Finding("var", line_of(text, match.start()), problem))
    return findings


def _is_custom_property(name: str) -> bool:
    return name.startswith("--") and name != "--"


def _duplicates(text: str) -> list[Finding]:
    return [
        Finding("duplicate", line_of(text, offset + rel), f"duplicate property {name}")
        for block, offset in blocks(text)
        for name, rel in _repeated_properties(block)
    ]


def _repeated_properties(block: str) -> list[tuple[str, int]]:
    """Return each property after its first use in the block, with its offset."""
    seen: set[str] = set()
    repeated: list[tuple[str, int]] = []
    for raw, rel in own_declarations(block):
        name, colon, _value = raw.partition(":")
        name = name.strip().lower()
        if not colon or not name or name.startswith("@"):
            continue
        if name in seen:
            repeated.append((name, rel))
        seen.add(name)
    return repeated


def _epub(text: str) -> list[Finding]:
    findings = [
        Finding("epub-fixed", line_of(text, match.start()), "EPUB cannot use fixed")
        for match in _FIXED.finditer(text)
    ]
    findings.extend(
        Finding("epub-vh", line_of(text, match.start()), "EPUB viewport unit")
        for match in _VH.finditer(text)
    )
    return findings


def _print_profile(text: str) -> list[Finding]:
    findings: list[Finding] = []
    if _PRINT.search(text) and _PAGE.search(text) is None:
        findings.append(Finding("print-page", 1, "print CSS needs an @page rule"))
    findings.extend(
        Finding("print-vh", line_of(text, match.start()), "print viewport unit")
        for match in _VH.finditer(text)
    )
    return findings
