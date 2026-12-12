"""Stdlib CSS checks catch the defects the fast hook reports."""

from __future__ import annotations

from typing import TYPE_CHECKING

import css_check
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

CORPUS = PLUGIN_DIR / "tests/fixtures/corpus"


def _codes(path: Path, profile: str) -> set[str]:
    findings = css_check.check_text(path.read_text(encoding="utf-8"), profile=profile)
    return {item.code for item in findings}


def test_important_is_reported() -> None:
    assert "important" in _codes(CORPUS / "important/faulty.css", "web")
    assert _codes(CORPUS / "important/corrected.css", "web") == set()


def test_duplicate_property_is_reported() -> None:
    assert "duplicate" in _codes(CORPUS / "duplicate/faulty.css", "web")
    assert _codes(CORPUS / "duplicate/corrected.css", "web") == set()


def test_broken_var_is_reported() -> None:
    assert "var" in _codes(CORPUS / "broken-var/faulty.css", "web")
    assert _codes(CORPUS / "broken-var/corrected.css", "web") == set()


def test_epub_fixed_position_is_reported() -> None:
    assert "epub-fixed" in _codes(CORPUS / "epub-fixed/faulty.css", "epub")
    assert _codes(CORPUS / "epub-fixed/corrected.css", "epub") == set()


def test_epub_viewport_height_is_reported() -> None:
    assert "epub-vh" in _codes(CORPUS / "epub-vh/faulty.css", "epub")
    assert _codes(CORPUS / "epub-vh/corrected.css", "epub") == set()


def test_print_without_page_rule_is_reported() -> None:
    assert "print-page" in _codes(CORPUS / "print-page/faulty.css", "print")
    assert _codes(CORPUS / "print-page/corrected.css", "print") == set()


def test_print_viewport_height_is_reported() -> None:
    assert "print-vh" in _codes(CORPUS / "print-vh/faulty.css", "print")
    assert _codes(CORPUS / "print-vh/corrected.css", "print") == set()


def test_good_web_css_is_clean() -> None:
    assert _codes(CORPUS / "good-web/corrected.css", "web") == set()


def test_empty_var_name_is_broken() -> None:
    findings = css_check.check_text(".x { color: var(); }", profile="web")
    assert {item.code for item in findings} == {"var"}


def test_quoted_important_and_var_are_ignored() -> None:
    text = '.x { content: "!important"; background: "var("; }'
    assert css_check.check_text(text, profile="web") == []


def test_nested_duplicate_property_is_reported() -> None:
    text = "@media screen { .x { color: red; color: blue; } }"
    findings = css_check.check_text(text, profile="web")
    assert "duplicate" in {item.code for item in findings}


def test_comment_marker_inside_string_does_not_hide_important() -> None:
    text = '.x { content: "/*"; } .y { color: red !important; } /* c */'
    findings = css_check.check_text(text, profile="web")
    assert "important" in {item.code for item in findings}
