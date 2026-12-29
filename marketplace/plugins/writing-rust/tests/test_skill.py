"""Validate SKILL.md frontmatter, the house flag-order convention, and content."""

from __future__ import annotations

import re

import pytest
from conftest import SKILL_DIR
from rust_doc_markers import parse_document

_SKILL_PATH = SKILL_DIR / "SKILL.md"
_SKILL_TEXT = _SKILL_PATH.read_text(encoding="utf-8")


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


def test_deny_lines_follow_the_house_flag_order() -> None:
    """Pins a house formatting convention, not a correctness property.

    Measured on clippy 0.1.98: ``-W clippy::pedantic -D warnings`` and
    ``-D warnings -W clippy::pedantic`` both exit 101 on a pedantic-only violation, because
    ``-D warnings`` promotes whatever sits at warn level after all flags are processed — it is
    not positional. This test exists only so every printed command in SKILL.md looks the same;
    it does not assert that the reverse order would break the gate, because it would not.

    Scoped to the actual printed gate commands (lines invoking ``cargo clippy``), because the
    house convention is specifically that "every printed command matches" — not that every
    prose mention of the string "-D warnings" must repeat the flag it is discussing. SKILL.md's
    own "What `-D warnings` does" section legitimately writes the reversed order once and
    "-D warnings alone" / "-W clippy::pedantic alone" once each, to report the clippy 0.1.98
    measurement that the reverse order does NOT break the gate. Those are evidence lines, not
    commands the skill tells a reader to type, so a document-wide unscoped scan would force
    either deleting that evidence or contorting its wording — the scope below keeps the
    convention meaningful without either.
    """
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
        "Parameters borrow and returns own",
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
    assert "Cloning is the right answer once the cost has been weighed" in _SKILL_TEXT


def test_every_rust_block_parses_under_the_marker_grammar() -> None:
    """Every fenced ```rust block in SKILL.md must carry a valid marker."""
    examples = parse_document(_SKILL_PATH)
    assert examples, "SKILL.md should contain at least one marked ```rust block"
    for example in examples:
        assert example.kind in {"good", "bad-gate", "bad-behavior", "illustrative"}


@pytest.mark.parametrize(
    "heading",
    [
        "## 1. Resolve the gate",
        "## What `-D warnings` does",
        "## Doctests and the MSRV check",
        "## 2. Run it, tiered",
        "## 3. Structure ownership right the first time",
        "## 4. Suppression policy",
        "## Behavior (judgment)",
        "## 5. Discipline",
        "## 6. Project deltas",
        "## Lightweight review after the gate",
        "## Dispatching Rust to a subagent",
    ],
)
def test_required_section_headings_present(heading: str) -> None:
    assert heading in _SKILL_TEXT, f"SKILL.md missing required heading: {heading!r}"


def test_skill_names_resolve_gate_contract() -> None:
    assert "resolve_gate.sh" in _SKILL_TEXT
    assert "--run" in _SKILL_TEXT


def test_skill_names_hooks_opt_in_marker() -> None:
    assert ".claude/writing-rust-gate.local" in _SKILL_TEXT
    assert re.search(r"refuse|tracked", _SKILL_TEXT, re.IGNORECASE)


def test_skill_names_strict_lints_toml_is_not_a_clippy_toml() -> None:
    assert "strict-lints.toml" in _SKILL_TEXT
    assert "clippy.toml" in _SKILL_TEXT


def test_skill_cites_the_clippy_levels_measurement() -> None:
    assert "docs/measurements/2026-08-21-clippy-levels.md" in _SKILL_TEXT


def test_skill_subagent_section_mentions_implementer() -> None:
    assert "rust-implementer" in _SKILL_TEXT


def test_skill_subagent_section_mentions_spawn_agent() -> None:
    assert "spawn_agent" in _SKILL_TEXT


def test_skill_subagent_section_mentions_codex_agents_dir() -> None:
    assert "~/.codex/agents/" in _SKILL_TEXT


def test_skill_subagent_section_no_project_scope_claim() -> None:
    """Regression guard: an old claim said a project .codex/agents/ also works.

    Codex reads agent definitions from the personal scope only (~/.codex/agents/);
    it never scans a project directory. Guard that the stale claim is gone and the
    corrected wording is present, so the test fails if the claim comes back.
    """
    marker = "## Dispatching Rust to a subagent"
    section = _SKILL_TEXT[_SKILL_TEXT.find(marker) :]
    assert "(personal) or" not in section, (
        "stale claim that Codex also reads a project's .codex/agents/ must be gone"
    )
    assert "personal scope only" in section, (
        "subagent section must say Codex reads .codex/agents/ from the personal "
        "scope only"
    )


def test_every_shipped_document_is_routed_from_the_skill() -> None:
    """Every shipped reference document is named somewhere in SKILL.md's routing table.

    ``rust-conventions.sample.md`` matches the ``rust-*.md`` glob but is not a reference
    document -- it is the project-conventions template `bind_project.py` scaffolds into
    ``.rust-conventions.md``, the same role `python-conventions.sample.md` plays for
    writing-python. SKILL.md's §6 already promises `.rust-conventions.md` by name; the
    sample template itself has no routing entry to check.
    """
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    for doc in sorted(SKILL_DIR.glob("rust-*.md")):
        if doc.name.endswith(".sample.md"):
            continue
        assert doc.name in text, f"{doc.name} is shipped but never routed to"


_ROUTING_DOC_PATTERN = re.compile(r"(?<![\w./])rust-[\w-]*\.md")
_NOT_SHIPPED_MARKER = "not shipped yet"


def test_every_routed_document_exists_unless_marked_not_shipped() -> None:
    """Reverse of test_every_shipped_document_is_routed_from_the_skill above: every
    rust-*.md filename SKILL.md routes a reader to must actually exist on disk, unless
    that mention is explicitly flagged with the not-shipped marker (SKILL.md
    deliberately previews `rust-embedded.md` and `rust-brownfield.md` ahead of
    shipping them). Recognising the marker rather than hardcoding those two names
    means a future deferred document is covered by the same rule.
    """
    for line in _SKILL_TEXT.splitlines():
        for match in _ROUTING_DOC_PATTERN.finditer(line):
            name = match.group(0)
            if (SKILL_DIR / name).is_file():
                continue
            assert _NOT_SHIPPED_MARKER in line.lower(), (
                f"{name} is routed to from SKILL.md but does not exist on disk, and "
                f"the line is not marked {_NOT_SHIPPED_MARKER!r}: {line!r}"
            )
