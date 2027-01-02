"""Validate SKILL.md frontmatter, hub contract, references, and house flag-order convention."""

from __future__ import annotations

import re

import pytest
from conftest import SKILL_DIR
from rust_doc_markers import parse_document

_SKILL_PATH = SKILL_DIR / "SKILL.md"
_SKILL_TEXT = _SKILL_PATH.read_text(encoding="utf-8")
_HOOKS_REF = SKILL_DIR / "references" / "hooks-and-subagents.md"
_HOOKS_TEXT = _HOOKS_REF.read_text(encoding="utf-8")
_SUPPRESSION_REF = SKILL_DIR / "references" / "suppression-and-judgment.md"
_SUPPRESSION_TEXT = _SUPPRESSION_REF.read_text(encoding="utf-8")


def test_skill_frontmatter_opens() -> None:
    """First line must be the frontmatter delimiter ---."""
    assert _SKILL_TEXT.splitlines()[0] == "---", (
        "SKILL.md must start with --- frontmatter"
    )


def test_skill_frontmatter_name() -> None:
    assert re.search(r"^name: writing-rust$", _SKILL_TEXT, re.MULTILINE), (
        "frontmatter must contain 'name: writing-rust'"
    )


def test_skill_description_has_positive_and_negative() -> None:
    """The frontmatter description must carry both a Positive and a Negative clause."""
    frontmatter = _SKILL_TEXT.split("---", 2)[1]
    assert "Positive:" in frontmatter, "description must carry a Positive clause"
    assert "Negative:" in frontmatter, "description must carry a Negative clause"
    assert frontmatter.index("Positive:") < frontmatter.index("Negative:"), (
        "Positive clause must precede the Negative clause"
    )
    assert "write-readably / edit-for-readability" in frontmatter
    assert "writing-docs" not in frontmatter


def test_skill_hub_stays_concise_and_free_of_stale_refs() -> None:
    assert len(_SKILL_TEXT.encode("utf-8")) <= 6_500
    for stale in (
        "writing-docs",
        "adversarial-review-reviewer",
        "gpt-5.6-terra",
        "2026-08-26",
    ):
        assert stale not in _SKILL_TEXT
        assert stale not in _HOOKS_TEXT
        assert stale not in _SUPPRESSION_TEXT


def test_deny_lines_follow_the_house_flag_order() -> None:
    """Pins the house formatting convention on printed cargo clippy commands."""
    for line in _SKILL_TEXT.splitlines():
        if "cargo clippy" not in line or "-D warnings" not in line:
            continue
        assert "-W clippy::pedantic" in line, line
        assert line.index("-W clippy::pedantic") < line.index("-D warnings"), line


def test_skill_does_not_claim_reverse_order_breaks_the_gate() -> None:
    """SKILL.md must not teach the false claim the design measurement corrected."""
    assert "disables the gate" not in _SKILL_TEXT
    assert "breaks the gate" not in _SKILL_TEXT


def test_skill_states_last_mention_wins_for_repeated_lints() -> None:
    assert re.search(r"last mention wins", _SKILL_TEXT, re.IGNORECASE), (
        "SKILL.md must state that repeating the same lint/group is the case that IS order-sensitive"
    )


@pytest.mark.parametrize(
    "trap_fragment",
    [
        "Parameters borrow",
        "Do not reach for `.clone()` as the first answer to a borrow error",
        "`Arc<Mutex<T>>` reached for by reflex is usually a message-passing problem",
        "A lifetime parameter on a struct is a promise to every caller",
        "`impl Trait`, generic parameters, and `dyn Trait` are three different contracts",
        "Iterate rather than index",
    ],
)
def test_six_ownership_traps_present(trap_fragment: str) -> None:
    assert trap_fragment in _SKILL_TEXT, f"missing ownership trap: {trap_fragment!r}"


def test_ownership_traps_are_numbered_one_through_six() -> None:
    section = _SKILL_TEXT.split("## 3. Structure ownership right the first time", 1)[1]
    section = section.split("## 4. Suppression policy", 1)[0]
    for n in range(1, 7):
        assert re.search(rf"^{n}\. ", section, re.MULTILINE), (
            f"§3 must number trap {n} as '{n}. ...'"
        )


def test_clone_exception_is_stated() -> None:
    """Trap 2's stated exception: cloning is correct once the cost has been weighed."""
    assert "cloning is the right answer once the cost has been weighed" in _SKILL_TEXT.lower()


def test_every_rust_block_parses_under_the_marker_grammar() -> None:
    """Every fenced ```rust block in SKILL.md and suppression reference carries a valid marker."""
    examples = parse_document(_SKILL_PATH) + parse_document(_SUPPRESSION_REF)
    assert examples, "suppression reference should contain marked ```rust blocks"
    for example in examples:
        assert example.kind in {"good", "bad-gate", "bad-behavior", "illustrative"}


@pytest.mark.parametrize(
    "heading",
    [
        "## 1. Resolve the gate",
        "## 2. Run it, tiered",
        "## 3. Structure ownership right the first time",
        "## 4. Suppression policy and judgment",
        "## Load only the needed reference",
        "## Review and subagent dispatch",
    ],
)
def test_required_section_headings_present(heading: str) -> None:
    assert heading in _SKILL_TEXT, f"SKILL.md missing required heading: {heading!r}"


def test_skill_names_resolve_gate_and_review_and_perf_pointers() -> None:
    for needle in (
        "resolve_gate.sh",
        "--run",
        "performance-budgets",
        "local-code-review",
        "rust-reviewer",
        "../../review-policy.json",
    ):
        assert needle in _SKILL_TEXT


def test_skill_names_hooks_opt_in_marker() -> None:
    assert ".claude/writing-rust-gate.local" in _SKILL_TEXT
    assert re.search(r"refuse|tracked", _SKILL_TEXT, re.IGNORECASE)


def test_skill_names_strict_lints_toml_is_not_a_clippy_toml() -> None:
    assert "strict-lints.toml" in _SKILL_TEXT
    assert "clippy.toml" in _SKILL_TEXT


def test_suppression_ref_cites_the_clippy_levels_measurement() -> None:
    assert "docs/measurements/2026-08-21-clippy-levels.md" in _SUPPRESSION_TEXT


def test_subagent_dispatch_references_implementer_and_personal_codex_scope() -> None:
    assert "rust-implementer" in _SKILL_TEXT
    assert "~/.codex/agents/" in _SKILL_TEXT
    assert "personal scope only" in _SKILL_TEXT
    assert "spawn_agent" in _HOOKS_TEXT
    assert "(personal) or" not in _SKILL_TEXT
    assert "(personal) or" not in _HOOKS_TEXT
    assert "personal scope only" in _HOOKS_TEXT


def test_every_shipped_document_is_routed_from_the_skill() -> None:
    """Every shipped reference document and references/*.md file is linked from SKILL.md."""
    for doc in sorted(SKILL_DIR.glob("rust-*.md")):
        if doc.name.endswith(".sample.md"):
            continue
        assert doc.name in _SKILL_TEXT, f"{doc.name} is shipped but never routed to"
    for ref in sorted((SKILL_DIR / "references").glob("*.md")):
        rel = f"references/{ref.name}"
        assert f"]({rel})" in _SKILL_TEXT, f"{rel} is shipped but never linked"


_ROUTING_DOC_PATTERN = re.compile(r"(?<![\w./])rust-[\w-]*\.md")
_NOT_SHIPPED_MARKER = "not shipped yet"


def test_every_routed_document_exists_unless_marked_not_shipped() -> None:
    for line in _SKILL_TEXT.splitlines():
        for match in _ROUTING_DOC_PATTERN.finditer(line):
            name = match.group(0)
            if (SKILL_DIR / name).is_file():
                continue
            assert _NOT_SHIPPED_MARKER in line.lower(), (
                f"{name} is routed to from SKILL.md but does not exist on disk, and "
                f"the line is not marked {_NOT_SHIPPED_MARKER!r}: {line!r}"
            )
