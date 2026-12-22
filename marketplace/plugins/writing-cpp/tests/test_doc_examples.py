"""Every marked block in a shipped document asserts what its marker claims."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

import cpp_doc_runner
import pytest
from conftest import FIXTURES_DIR, SKILL_DIR, requires_tools
from cpp_doc_markers import DocExample, parse_document

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

SHIPPED: Final = sorted(SKILL_DIR.glob("cpp-*.md"))
SAMPLE: Final = FIXTURES_DIR / "doc_markers" / "sample.md"
needs_toolchain = requires_tools("clang++", "g++", "clang-tidy", "clang-format")


def _ids(examples: list[DocExample]) -> list[str]:
    return [
        f"{example.doc}:{example.index}:{example.kind}:{example.slug}"
        for example in examples
    ]


SHIPPED_EXAMPLES: Final = [
    example for doc in SHIPPED for example in parse_document(doc)
]
SAMPLE_EXAMPLES: Final = parse_document(SAMPLE)


def test_shipped_documents_exist_or_say_why_not() -> None:
    """With no marked cpp-*.md block yet there is nothing to collect, and this says so."""
    if not SHIPPED_EXAMPLES:
        pytest.skip("no cpp-*.md documents with marked blocks yet; Task 5 writes them")
    assert SHIPPED


@needs_toolchain
@pytest.mark.parametrize("example", SHIPPED_EXAMPLES, ids=_ids(SHIPPED_EXAMPLES))
def test_marker_matches_reality(
    example: DocExample, doc_scratch: Callable[[str], Path]
) -> None:
    result = cpp_doc_runner.run_block(
        example, doc_scratch(example.doc.removesuffix(".md"))
    )
    if result.ok and result.skip_reason:
        pytest.skip(f"{example.doc} block {example.index}: {result.skip_reason}")
    assert result.ok, (
        f"{example.doc} block {example.index} ({example.kind}): {result.reason}"
    )


@needs_toolchain
@pytest.mark.parametrize("example", SAMPLE_EXAMPLES, ids=_ids(SAMPLE_EXAMPLES))
def test_sample_marker_matches_reality(
    example: DocExample, doc_scratch: Callable[[str], Path]
) -> None:
    """The fixture document keeps the harness exercised while no shipped document exists."""
    result = cpp_doc_runner.run_block(example, doc_scratch(f"sample-{example.doc}"))
    assert result.ok, (
        f"{example.doc} block {example.index} ({example.kind}): {result.reason}"
    )
