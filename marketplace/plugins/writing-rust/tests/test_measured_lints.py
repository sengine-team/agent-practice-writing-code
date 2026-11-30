"""Clippy still catches what the measurement record says it catches."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Final

from conftest import FIXTURES_DIR, clippy_pedantic, requires_cargo, run_cargo

if TYPE_CHECKING:
    import subprocess

CORPUS: Final = FIXTURES_DIR / "corpus"
EXPECTED: Final = CORPUS / "expected-lints.json"

# Line ranges (inclusive) of each defect_NN_ item: its doc comment through its closing brace, as
# read from marketplace/plugins/writing-rust/tests/fixtures/corpus/src/lib.rs. defect_17 is a
# special case: clippy's large_enum_variant lint fires on the Defect17Shape enum declaration that
# precedes defect_17_large_enum_variant, not inside the function body, so defect 17's range starts
# at that enum's doc comment rather than at the function itself.
ITEM_LINE_RANGES: Final[dict[int, tuple[int, int]]] = {
    1: (15, 22),
    2: (24, 32),
    3: (34, 41),
    4: (43, 46),
    5: (48, 51),
    6: (53, 57),
    7: (59, 63),
    8: (65, 68),
    9: (70, 73),
    10: (75, 78),
    11: (80, 83),
    12: (85, 88),
    13: (90, 100),
    14: (102, 112),
    15: (114, 118),
    16: (120, 126),
    17: (128, 139),
}

# Lints that land inside a defect's span but speak to something other than the defect that span is
# named for (see docs/measurements/2026-08-21-clippy-levels.md). must_use_candidate is corpus-wide
# noise, firing on nearly every function regardless of its defect. The other three are nursery-level
# lints that resolve to one or two specific functions but are still unrelated to the defect those
# functions are named for. None of them is ever attributed to a defect.
KNOWN_NOISE_LINTS: Final = frozenset(
    {
        "clippy::must_use_candidate",
        "clippy::too_long_first_doc_paragraph",
        "clippy::missing_const_for_fn",
        "clippy::option_if_let_else",
    }
)


def _defect_for_line(line: int) -> int | None:
    """Resolve a diagnostic's primary-span line back to the enclosing defect_NN_ item."""
    for defect, (start, end) in ITEM_LINE_RANGES.items():
        if start <= line <= end:
            return defect
    return None


def _observed_mapping(result: subprocess.CompletedProcess[str]) -> dict[int, set[str]]:
    """Attribute each fired, non-noise lint to the defect whose item span contains it.

    This is the same span-resolution logic used to build the measurement record by hand: parse
    each JSON diagnostic, exclude corpus-wide noise lints, resolve the primary span's line to a
    defect item, and record which lint fired on which defect.
    """
    observed: dict[int, set[str]] = {defect: set() for defect in ITEM_LINE_RANGES}
    for line in result.stdout.splitlines():
        if not line.startswith("{"):
            continue
        message = json.loads(line).get("message", {})
        code = message.get("code")
        if not code:
            continue
        name = code["code"]
        if name in KNOWN_NOISE_LINTS:
            continue
        for span in message.get("spans", []):
            if not span.get("is_primary"):
                continue
            defect = _defect_for_line(span["line_start"])
            if defect is not None:
                observed[defect].add(name)
    return observed


def _recorded_mapping(levels: set[str]) -> dict[int, set[str]]:
    """Build defect -> {lint} from expected-lints.json, restricted to the given levels.

    A defect recorded at a level outside *levels* (or recorded as ``null``) maps to the empty set,
    matching what a run that does not include that level should observe.
    """
    recorded = json.loads(EXPECTED.read_text(encoding="utf-8"))
    mapping: dict[int, set[str]] = {}
    for key, entry in recorded.items():
        defect = int(key)
        mapping[defect] = {entry["lint"]} if entry["level"] in levels else set()
    return mapping


def test_every_defect_has_a_recorded_verdict() -> None:
    recorded = json.loads(EXPECTED.read_text(encoding="utf-8"))
    assert sorted(int(key) for key in recorded) == list(range(1, 18))


@requires_cargo
def test_pedantic_catches_exactly_the_recorded_set() -> None:
    expected = _recorded_mapping({"default", "pedantic"})
    result = run_cargo(
        *clippy_pedantic(
            "--message-format=json", "--manifest-path", str(CORPUS / "Cargo.toml")
        ),
    )
    observed = _observed_mapping(result)
    assert observed == expected, _mismatch_report(observed, expected)


@requires_cargo
def test_nursery_catches_exactly_the_recorded_set() -> None:
    """Pin the nursery-level measurement by span-resolved attribution, not raw lint presence.

    A set-of-lint-codes comparison cannot tell "this lint fired on the defect it is recorded
    against" from "this lint fired somewhere, on any defect" -- a lint that is really just noise
    for one defect can still make such a check pass if it happens to also be the recorded lint
    for a different defect, or if the record wrongly credits it in the first place. Attributing by
    span, the same way the measurement record itself was built, is what makes a wrong attribution
    (like crediting a nursery-only noise lint to a defect it does not belong to) show up as a
    mismatch instead of passing silently.
    """
    expected = _recorded_mapping({"default", "pedantic", "nursery"})
    result = run_cargo(
        "clippy",
        "--message-format=json",
        "--manifest-path",
        str(CORPUS / "Cargo.toml"),
        "--",
        "-W",
        "clippy::pedantic",
        "-W",
        "clippy::nursery",
        "-D",
        "warnings",
    )
    observed = _observed_mapping(result)
    assert observed == expected, _mismatch_report(observed, expected)


def _mismatch_report(
    observed: dict[int, set[str]], expected: dict[int, set[str]]
) -> str:
    mismatches = {
        defect: {"observed": observed[defect], "expected": expected[defect]}
        for defect in sorted(expected)
        if observed[defect] != expected[defect]
    }
    return f"observed attribution != recorded attribution: {mismatches}"
