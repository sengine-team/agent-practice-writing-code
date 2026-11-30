"""The marker parser reads a declared kind from every Rust block."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from conftest import FIXTURES_DIR
from rust_doc_markers import DEFAULT_EDITION, MarkerError, parse_document

if TYPE_CHECKING:
    from pathlib import Path

SAMPLE = FIXTURES_DIR / "doc_markers" / "sample.md"


def test_parses_kind_and_default_edition() -> None:
    examples = parse_document(SAMPLE)
    assert examples[0].kind == "good"
    assert examples[0].edition == DEFAULT_EDITION


def test_explicit_edition_overrides_the_default() -> None:
    examples = parse_document(SAMPLE)
    assert examples[1].kind == "bad-gate"
    assert examples[1].edition == "2021"


def test_hidden_lines_are_split_from_the_body() -> None:
    examples = parse_document(SAMPLE)
    assert examples[2].hidden == ("use std::collections::HashMap;",)
    assert "use std::collections::HashMap;" not in examples[2].body


def test_attribute_lines_are_not_treated_as_hidden() -> None:
    """A line like ``#[derive(Debug)]`` has no space after ``#`` and stays visible.

    Rust attributes are always written ``#[...]`` or ``#![...]``, with no space
    between ``#`` and ``[``, so this never collides with the hidden-line prefix
    rule, which only ever matches an exact ``# `` (hash, space).
    """
    examples = parse_document(SAMPLE)
    assert "#[derive(Debug)]" in examples[2].body


def test_missing_marker_is_an_error(tmp_path: Path) -> None:
    doc = tmp_path / "bad.md"
    doc.write_text("```rust\nfn main() {}\n```\n", encoding="utf-8")
    with pytest.raises(MarkerError):
        parse_document(doc)


def test_unknown_kind_is_an_error(tmp_path: Path) -> None:
    doc = tmp_path / "bad.md"
    doc.write_text("```rust\n// nope\nfn main() {}\n```\n", encoding="utf-8")
    with pytest.raises(MarkerError):
        parse_document(doc)


@pytest.mark.parametrize(
    "marker_line",
    [
        "// good extra words",
        "//good",
        "// Good",
        "// good edition=2020",
    ],
)
def test_malformed_markers_are_errors(tmp_path: Path, marker_line: str) -> None:
    doc = tmp_path / "bad.md"
    doc.write_text(f"```rust\n{marker_line}\nfn main() {{}}\n```\n", encoding="utf-8")
    with pytest.raises(MarkerError):
        parse_document(doc)


def test_empty_block_is_an_error(tmp_path: Path) -> None:
    doc = tmp_path / "bad.md"
    doc.write_text("```rust\n```\n", encoding="utf-8")
    with pytest.raises(MarkerError):
        parse_document(doc)


def test_hidden_marker_after_visible_content_is_an_error(tmp_path: Path) -> None:
    """Once the prefix ends, a stray ``# `` line is an error, not silent data loss."""
    doc = tmp_path / "bad.md"
    doc.write_text(
        "```rust\n// good\nfn main() {}\n# leftover\n```\n", encoding="utf-8"
    )
    with pytest.raises(MarkerError):
        parse_document(doc)


def test_attribute_with_space_after_visible_content_is_an_error(
    tmp_path: Path,
) -> None:
    """``# [derive(Debug)]`` is valid Rust; past the prefix it must not be hidden."""
    doc = tmp_path / "bad.md"
    doc.write_text(
        "```rust\n// good\nfn main() {}\n# [derive(Debug)]\nstruct Foo;\n```\n",
        encoding="utf-8",
    )
    with pytest.raises(MarkerError):
        parse_document(doc)


def test_double_hash_escape_renders_a_visible_hash_line(tmp_path: Path) -> None:
    """``## `` inside the prefix renders visible, with one hash stripped."""
    doc = tmp_path / "ok.md"
    doc.write_text(
        "```rust\n// good\n## a literal hash line\nfn main() {}\n```\n",
        encoding="utf-8",
    )
    examples = parse_document(doc)
    assert examples[0].hidden == ()
    assert "# a literal hash line" in examples[0].body


def test_block_comment_with_a_hash_line_survives_intact(tmp_path: Path) -> None:
    """A block comment nested in real code is indented, so it never hits '# '.

    Once code has ended the prefix, hiding is confined to lines that start with
    a bare "# " at column zero. A block comment nested inside a function body is
    indented under real formatting, so a line inside it that reads "# a note"
    keeps its leading whitespace and never matches that rule -- it passes
    through untouched, unlike the old global scan, which stripped it regardless
    of position and desynchronized the comment's open/close pair.
    """
    doc = tmp_path / "ok.md"
    doc.write_text(
        "```rust\n"
        "// good\n"
        "fn demo() {\n"
        "    /*\n"
        "     * # nested note\n"
        "     */\n"
        "}\n"
        "```\n",
        encoding="utf-8",
    )
    examples = parse_document(doc)
    assert examples[0].hidden == ()
    assert "/*" in examples[0].body
    assert "# nested note" in examples[0].body
    assert "*/" in examples[0].body


def test_doc_comment_with_a_nested_fence_survives_intact(tmp_path: Path) -> None:
    """A ```` ``` ```` inside a ``///`` doc comment must not close the block early."""
    doc = tmp_path / "ok.md"
    doc.write_text(
        "```rust\n"
        "// good\n"
        "/// Example:\n"
        "///\n"
        "/// ```\n"
        "/// let x = 1;\n"
        "/// ```\n"
        "fn foo() -> i32 {\n"
        "    1\n"
        "}\n"
        "```\n",
        encoding="utf-8",
    )
    examples = parse_document(doc)
    assert len(examples) == 1
    assert "fn foo() -> i32 {" in examples[0].body
    assert "let x = 1;" in examples[0].body


def test_rust_fence_with_info_string_is_an_error(tmp_path: Path) -> None:
    doc = tmp_path / "bad.md"
    doc.write_text("```rust,ignore\nfn main() {}\n```\n", encoding="utf-8")
    with pytest.raises(MarkerError):
        parse_document(doc)


def test_trailing_whitespace_on_opening_fence_is_tolerated(tmp_path: Path) -> None:
    doc = tmp_path / "ok.md"
    doc.write_text("```rust   \n// good\nfn main() {}\n```\n", encoding="utf-8")
    examples = parse_document(doc)
    assert examples[0].kind == "good"
