"""Public skill discovery and completion contracts."""

from __future__ import annotations

from conftest import PLUGIN_DIR

SKILL = PLUGIN_DIR / "skills/writing-html/SKILL.md"


def test_skill_has_html5_xhtml_and_completion_contract() -> None:
    text = SKILL.read_text(encoding="utf-8")
    for term in (
        "name: writing-html",
        "Use when",
        "HTML5",
        "XHTML",
        "EPUB",
        "web-html5",
        "epub-xhtml5-se",
        "static-docs",
        "html-conventions.toml",
        "se.css",
        "xmlns:epub",
        "epub:type",
        "<br/>",
        "xmllint",
        "html-validate",
        "ast-grep",
        "lychee --offline --include-fragments",
        "html_fast_check.py",
        "40ms",
        "100ms",
        "--run",
        "DONE",
        "Hooks",
        "review-policy.json",
        "authorization",
        "javascript:",
        "alt",
        "lang",
        "title",
    ):
        assert term in text, term
