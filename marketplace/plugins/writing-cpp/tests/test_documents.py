"""Every shipped reference document has the parts the skill promises."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

import pytest
from conftest import SKILL_DIR
from cpp_doc_markers import parse_document

if TYPE_CHECKING:
    from pathlib import Path

SAMPLE_NAME: Final = "cpp-conventions.sample.md"
DOCUMENTS: Final = sorted(
    path for path in SKILL_DIR.glob("cpp-*.md") if path.name != SAMPLE_NAME
)
RULES_HEADING: Final = "## When the project's rules differ"
GOOD_KINDS: Final = frozenset({"good"})
BAD_KINDS: Final = frozenset({"bad-gate", "bad-behavior"})


def _skip_if_empty() -> None:
    if not DOCUMENTS:
        pytest.skip("no cpp-*.md reference documents yet; Task 5 writes them")


ELEVEN_DOCUMENTS: Final = (
    "cpp-versions.md",
    "cpp-errors.md",
    "cpp-concurrency.md",
    "cpp-antipatterns.md",
    "cpp-testing.md",
    "cpp-interop.md",
    "cpp-serialization.md",
    "cpp-cli.md",
    "cpp-services.md",
    "cpp-api.md",
    "cpp-build.md",
)


def test_all_eleven_documents_exist() -> None:
    missing = [name for name in ELEVEN_DOCUMENTS if not (SKILL_DIR / name).is_file()]
    assert not missing, f"missing reference documents: {', '.join(missing)}"


def test_documents_exist_or_say_why_not() -> None:
    _skip_if_empty()
    assert DOCUMENTS


@pytest.mark.parametrize("doc", DOCUMENTS, ids=[d.name for d in DOCUMENTS])
def test_each_document_has_a_good_and_a_bad_block(doc: Path) -> None:
    kinds = {example.kind for example in parse_document(doc)}
    assert kinds & GOOD_KINDS, f"{doc} has no good block"
    assert kinds & BAD_KINDS, f"{doc} has no bad-gate or bad-behavior block"


@pytest.mark.parametrize("doc", DOCUMENTS, ids=[d.name for d in DOCUMENTS])
def test_each_document_states_what_changes_under_project_rules(doc: Path) -> None:
    lines = doc.read_text(encoding="utf-8").splitlines()
    assert RULES_HEADING in lines, f"{doc} lacks the heading {RULES_HEADING!r}"


ANTIPATTERN_PREFIXES: Final = (
    "raw-new",
    "shared-ptr",
    "dangling-view",
    "use-after-move",
    "special-members",
    "invalidation",
    "auto-copy",
    "lambda-capture",
)


def test_antipatterns_has_eight_good_bad_pairs_by_slug() -> None:
    document = SKILL_DIR / "cpp-antipatterns.md"
    assert document.is_file(), f"{document} does not exist yet"
    kinds = {example.slug: example.kind for example in parse_document(document)}
    for prefix in ANTIPATTERN_PREFIXES:
        slug = prefix.replace("-", "_")
        assert kinds.get(f"{slug}_good") in GOOD_KINDS, f"no good block {slug}_good"
        assert kinds.get(f"{slug}_bad") in BAD_KINDS, f"no bad block {slug}_bad"
