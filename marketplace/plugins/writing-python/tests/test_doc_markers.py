"""Unit tests for the doc-example marker parser."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from doc_markers import DEFAULT_VERSION, MarkerError, parse_document

if TYPE_CHECKING:
    from pathlib import Path


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "doc.md"
    path.write_text(body, encoding="utf-8")
    return path


def test_parses_each_kind(tmp_path: Path) -> None:
    doc = _write(
        tmp_path,
        "# T\n\n"
        "```python\n# good\nx = 1\n```\n\n"
        "```python\n# bad-gate\nimport os\n```\n\n"
        "```python\n# bad-behavior\ny = 2\n```\n\n"
        "```python\n# illustrative\nz = 3\n```\n",
    )
    kinds = [ex.kind for ex in parse_document(doc)]
    assert kinds == ["good", "bad-gate", "bad-behavior", "illustrative"]


def test_index_and_doc_name_are_recorded(tmp_path: Path) -> None:
    doc = _write(
        tmp_path,
        "```python\n# good\nx = 1\n```\n\n```python\n# good\ny = 2\n```\n",
    )
    examples = parse_document(doc)
    assert [ex.index for ex in examples] == [0, 1]
    assert {ex.doc for ex in examples} == {"doc.md"}


def test_body_retains_the_marker_line(tmp_path: Path) -> None:
    doc = _write(tmp_path, "```python\n# good\nx = 1\n```\n")
    assert parse_document(doc)[0].body == "# good\nx = 1\n"


def test_default_version_applies_without_frontmatter(tmp_path: Path) -> None:
    doc = _write(tmp_path, "```python\n# good\nx = 1\n```\n")
    assert parse_document(doc)[0].version == DEFAULT_VERSION


def test_frontmatter_sets_the_document_default(tmp_path: Path) -> None:
    doc = _write(
        tmp_path,
        '---\nexample_python_version: "3.13"\n---\n\n```python\n# good\nx = 1\n```\n',
    )
    assert parse_document(doc)[0].version == "3.13"


def test_block_suffix_overrides_the_document_default(tmp_path: Path) -> None:
    doc = _write(
        tmp_path,
        '---\nexample_python_version: "3.13"\n---\n\n'
        "```python\n# good py=3.14\nx = 1\n```\n",
    )
    assert parse_document(doc)[0].version == "3.14"


@pytest.mark.parametrize(
    "first_line",
    [
        "x = 1",  # no marker at all
        "# nope",  # unrecognized kind
        "#good",  # missing the space the grammar requires
        "# good py=3",  # malformed version, needs digit.digit+
        "# good py=three.twelve",  # non-numeric version
        "# py=3.12 good",  # kind must come first
        "# GOOD",  # kinds are lowercase
    ],
)
def test_malformed_marker_raises(tmp_path: Path, first_line: str) -> None:
    doc = _write(tmp_path, f"```python\n{first_line}\ny = 2\n```\n")
    with pytest.raises(MarkerError):
        parse_document(doc)


def test_error_names_the_document_and_index(tmp_path: Path) -> None:
    doc = _write(
        tmp_path,
        "```python\n# good\nx = 1\n```\n\n```python\nbroken = 1\n```\n",
    )
    with pytest.raises(MarkerError, match=r"doc\.md.*block 1"):
        parse_document(doc)


def test_non_python_fences_are_ignored(tmp_path: Path) -> None:
    doc = _write(
        tmp_path,
        "```toml\nkey = 1\n```\n\n```python\n# good\nx = 1\n```\n",
    )
    assert len(parse_document(doc)) == 1


def test_empty_document_yields_no_examples(tmp_path: Path) -> None:
    assert parse_document(_write(tmp_path, "# Heading only\n")) == []
