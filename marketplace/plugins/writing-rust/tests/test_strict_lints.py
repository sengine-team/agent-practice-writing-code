"""The shipped lint table is a Cargo.toml fragment with reasoned allows only."""

from __future__ import annotations

import re
import tomllib
from typing import Final

from conftest import PLUGIN_DIR, STRICT_LINTS

_CLIPPY: Final = "clippy"

# The evidence file strict-lints.toml's own header comment says every allow entry must trace
# back to. Task 3 wrote it; Task 14 only reads it.
_MEASUREMENT_RECORD: Final = (
    PLUGIN_DIR.parents[2] / "docs" / "measurements" / "2026-08-21-clippy-levels.md"
)

# The reason for an entry lives as a comment on the line directly above it, not as a key inside
# the entry's own TOML table. Cargo's `[lints]` table recognizes only `level` and `priority`; a
# third `reason` key there does not fail a build, but it does print a permanent
# `unused manifest key` warning on every build of every crate that pastes this table into its own
# Cargo.toml. Reproduced directly against a fresh crate before this file moved reason text out.
_REASON_COMMENT_RE: Final = re.compile(r"^#\s*reason:\s*\S")


def _lints() -> dict[str, object]:
    with STRICT_LINTS.open("rb") as handle:
        parsed = tomllib.load(handle)
    return parsed["lints"][_CLIPPY]


def _allow_entry_lint_names() -> list[str]:
    """Return the clippy lint name for every allow entry.

    Parsed line-by-line, the same way ``test_every_allow_entry_carries_a_reason`` already scans
    this file, rather than through the parsed TOML table, so this stays a plain string check with
    nothing to type-narrow. A cargo lints table accepts either underscores or hyphens in a lint's
    key; this file's convention (set by the Task 4 skeleton's own example) is hyphens, so this
    reverses that back to the ``clippy::snake_case`` form the measurement record and clippy's own
    output use. This only reads the entry's own key -- never the ``# reason: ...`` comment above
    it -- so it keeps working unchanged regardless of where the reason text lives.
    """
    names: list[str] = []
    for line in STRICT_LINTS.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or '"allow"' not in stripped:
            continue
        key = stripped.split("=", 1)[0].strip()
        names.append(f"clippy::{key.replace('-', '_')}")
    return names


def test_pedantic_is_warn_at_negative_priority() -> None:
    assert _lints()["pedantic"] == {"level": "warn", "priority": -1}


def test_no_nursery_or_cargo_group() -> None:
    table = _lints()
    assert "nursery" not in table
    assert "cargo" not in table


def test_every_allow_entry_carries_a_reason() -> None:
    """Every ``level = "allow"`` entry has a ``# reason: ...`` comment directly above it.

    Checked by adjacency -- the line immediately before the entry line, with nothing in
    between -- not by scanning the whole file for a comment somewhere earlier. That is what
    makes this non-vacuous: an allow entry with no reason line directly above it (a blank line,
    an unrelated comment, or nothing at all) still fails here, the same as it would have failed
    the old same-line check for a missing inline ``reason = "..."`` field.
    """
    lines = STRICT_LINTS.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or '"allow"' not in stripped:
            continue
        assert index > 0, f"allow entry has no line above it at all: {line.strip()}"
        previous = lines[index - 1]
        assert _REASON_COMMENT_RE.match(previous.strip()), (
            f"allow entry with no '# reason: ...' comment directly above it: {line.strip()!r} "
            f"(preceding line was {previous!r})"
        )


def test_every_allow_entry_traces_to_the_measurement_record() -> None:
    """Nobody can add an allow without a measurement behind it.

    Each allow entry's lint name must appear in
    docs/measurements/2026-08-21-clippy-levels.md, so an allow with no measurement behind it
    fails this test instead of shipping silently. This is unaffected by where the reason text
    lives -- it has always resolved the lint name from the entry's own key, never from reason
    text -- but it is re-verified here (alongside the reason-adjacency test above) any time the
    file's format changes, so a bogus allow entry with no measurement behind it still fails even
    after that format changes.
    """
    names = _allow_entry_lint_names()
    assert names, "expected at least one measured allow entry"
    record = _MEASUREMENT_RECORD.read_text(encoding="utf-8")
    for lint in names:
        assert lint in record, f"allow entry {lint} has no measurement behind it"
