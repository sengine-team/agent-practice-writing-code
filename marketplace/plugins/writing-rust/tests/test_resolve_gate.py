"""resolve_gate.sh prints a stable contract and runs a read-only pedantic check."""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING, Final

from conftest import FIXTURES_DIR, SKILL_DIR, requires_cargo

if TYPE_CHECKING:
    from pathlib import Path

GATE: Final = SKILL_DIR / "resolve_gate.sh"
SOURCE_SUPPRESSION_MESSAGE: Final = (
    "source-level suppression of the whole pedantic group"
)


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(GATE), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_print_mode_follows_the_house_flag_order() -> None:
    """Pins a house formatting convention, not a clippy correctness property.

    -W clippy::pedantic is written before -D warnings only so every printed
    command matches. Both orders catch a pedantic-only violation; see the
    FLAG ORDER comment in resolve_gate.sh.
    """
    result = _run(str(FIXTURES_DIR / "clean_crate"))
    assert result.returncode == 0
    line = next(entry for entry in result.stdout.splitlines() if "clippy" in entry)
    assert line.index("-W clippy::pedantic") < line.index("-D warnings")


@requires_cargo
def test_run_mode_passes_a_clean_crate() -> None:
    assert _run("--run", str(FIXTURES_DIR / "clean_crate")).returncode == 0


@requires_cargo
def test_run_mode_fails_a_pedantic_only_violation() -> None:
    assert _run("--run", str(FIXTURES_DIR / "pedantic_only_crate")).returncode == 1


def test_run_mode_reports_could_not_run_on_a_missing_dir() -> None:
    assert _run("--run", str(FIXTURES_DIR / "no_such_crate")).returncode == 2


def test_run_mode_reports_could_not_run_on_a_missing_manifest(tmp_path: Path) -> None:
    assert _run("--run", str(tmp_path)).returncode == 2


def test_print_mode_lets_a_declared_lints_table_govern() -> None:
    """Rung 2: a [lints.clippy] table in Cargo.toml supplies the lint level.

    The printed lint command drops -W clippy::pedantic and keeps only -D warnings, so the
    project's own table governs instead of the hardcoded flag. The source line is
    distinguishable from both "source: makefile" and "source: cargo" so a consumer can tell
    which rung matched.
    """
    result = _run(str(FIXTURES_DIR / "lints_table_crate"))
    assert result.returncode == 0
    assert "source: cargo-lints-table" in result.stdout
    line = next(entry for entry in result.stdout.splitlines() if "clippy" in entry)
    assert "-D warnings" in line
    assert "-W clippy::pedantic" not in line


def test_print_mode_recognizes_a_pedantic_only_subtable() -> None:
    """Print mode's rung detection must agree with --run's real TOML parse.

    `pedantic_subtable_only_crate` declares only `[lints.clippy.pedantic]`, with no
    separate `[lints.clippy]` header line. The old print-mode detector was a grep for that
    literal header, so it missed this manifest and fell through to rung 3 even though --run's
    real parse (`_pedantic_group_status`) already recognized the same `lints.clippy` table
    structurally. Print mode now shares that parse, so this manifest must land on rung 2 in
    both modes.
    """
    result = _run(str(FIXTURES_DIR / "pedantic_subtable_only_crate"))
    assert result.returncode == 0
    assert "source: cargo-lints-table" in result.stdout
    line = next(entry for entry in result.stdout.splitlines() if "clippy" in entry)
    assert "-D warnings" in line
    assert "-W clippy::pedantic" not in line


def test_print_mode_bare_cargo_is_unaffected_by_the_new_branch() -> None:
    """A crate with no [lints.clippy] table still falls through to rung 3."""
    result = _run(str(FIXTURES_DIR / "clean_crate"))
    assert "source: cargo\n" in result.stdout
    assert "source: cargo-lints-table" not in result.stdout


@requires_cargo
def test_run_mode_passes_a_clean_lints_table_crate() -> None:
    assert _run("--run", str(FIXTURES_DIR / "lints_table_crate")).returncode == 0


@requires_cargo
def test_run_mode_honors_a_declared_lints_table_without_the_pedantic_flag() -> None:
    """The table alone -- with no -W clippy::pedantic on the command line -- must deny.

    lints_table_violation_crate carries the same pedantic-only defect as
    pedantic_only_crate (an infallible `as` cast that clippy::cast_lossless flags), but its
    Cargo.toml declares `[lints.clippy]` with pedantic at warn level instead of relying on a
    command-line flag. A returncode of 1 here is only meaningful together with
    test_print_mode_lets_a_declared_lints_table_govern, which asserts directly (by string,
    not by exit code) that --run's clippy invocation omits -W clippy::pedantic when the table
    is present -- exit 1 alone would not distinguish "the table governed" from "the script
    still silently passed -W clippy::pedantic on the command line".
    """
    assert (
        _run("--run", str(FIXTURES_DIR / "lints_table_violation_crate")).returncode == 1
    )


@requires_cargo
def test_run_mode_overrides_a_table_that_allows_pedantic_away() -> None:
    """A crate whose table sets `pedantic = { level = "allow" }` over a real pedantic
    defect must still fail --run.

    This is the suppression SKILL.md section 4 rule 1 forbids: a crate-wide, unreasoned
    allow of the whole pedantic group. Honoring it here (as rung 2's "config-as-spec" print-mode
    behavior does) would let a subagent silence --run, the backstop that exists specifically to
    catch a suppression a subagent's own output introduced. `pedantic_allowed_crate` carries the
    same `as`-cast defect as `pedantic_only_crate` and `lints_table_violation_crate`, but wraps it
    in a table that actively allows pedantic rather than omitting or warning on it.
    """
    assert _run("--run", str(FIXTURES_DIR / "pedantic_allowed_crate")).returncode == 1


@requires_cargo
def test_run_mode_still_honors_a_narrow_reasoned_allow_under_active_pedantic() -> None:
    """Forcing pedantic back on for a table that allows the whole group away must not also
    stomp a legitimate, narrowly-scoped allow nested under a table that keeps pedantic active.

    `lints_table_narrow_allow_crate` mirrors the shape this plugin's own shipped
    `strict-lints.toml` ships: `pedantic = { level = "warn" }` plus a narrower
    `must-use-candidate = { level = "allow" }`. That table does not set the pedantic group
    itself to "allow", so it is not the suppression the override above targets, and --run must
    keep passing a crate whose only pedantic-shaped defect is the one the table already excuses
    by name.
    """
    assert (
        _run("--run", str(FIXTURES_DIR / "lints_table_narrow_allow_crate")).returncode
        == 0
    )


@requires_cargo
def test_run_mode_ignores_a_comment_that_mentions_pedantic_and_allow() -> None:
    """A comment line is not a suppression, even when it contains both trigger words.

    `_pedantic_group_allowed` is a line-oriented text match, not a TOML parse: before this
    test, a `# reason: ...`-shaped comment inside the `[lints.clippy]` block that happened to
    mention both "pedantic" and "allow" -- exactly the style strict-lints.toml ships next to
    its narrow allows, though no single line of the shipped file happens to trigger it --
    flipped a clean crate into the "table allows pedantic away" branch. That branch appends
    `-W clippy::pedantic` on the command line, which (per cargo's command-line-over-manifest
    precedence, exercised the same way in test_doc_examples.py's `_clippy_with_manifest_table`)
    silences the table's own priority-based narrow allow along with it, so the crate's
    `must-use-candidate` violation would have fired and failed a crate this table's own
    `pedantic = warn` plus a reasoned narrow allow already excuses cleanly.
    `lints_table_narrow_allow_commented_crate` mirrors `lints_table_narrow_allow_crate` exactly
    (same `pedantic = warn`, same narrow `must-use-candidate = allow`, same clean `pub fn add`)
    but adds that comment line. It must still pass.
    """
    assert (
        _run(
            "--run", str(FIXTURES_DIR / "lints_table_narrow_allow_commented_crate")
        ).returncode
        == 0
    )


@requires_cargo
def test_run_mode_still_fails_a_real_pedantic_defect_despite_the_comment() -> None:
    """The comment-ignoring fix above must not also blind --run to a genuine defect.

    `lints_table_narrow_allow_commented_violation_crate` carries the same table and the same
    trigger-word comment as the fixture above, but its code trips `clippy::cast_lossless` (the
    same infallible `as` cast used by `pedantic_only_crate` and `lints_table_violation_crate`),
    a pedantic lint the narrow allow does not cover. `pedantic = warn` in the table already
    catches it without any forcing, so this must still fail --run.
    """
    assert (
        _run(
            "--run",
            str(FIXTURES_DIR / "lints_table_narrow_allow_commented_violation_crate"),
        ).returncode
        == 1
    )


@requires_cargo
def test_run_mode_overrides_a_pedantic_subtable_that_allows_it_away() -> None:
    """A `[lints.clippy.pedantic]` sub-table setting `level = "allow"` must still fail --run.

    This is the exact regression a reviewer found in the old line-oriented awk detector:
    `pedantic_allowed_subtable_crate`'s manifest opens `[lints.clippy]` (so the old detector's
    `in_block` heuristic turns on) and then immediately reopens as
    `[lints.clippy.pedantic]\\nlevel = "allow"` -- a header line the old detector's own
    block-end rule (`/^\\[/  { in_block=0 }`) treated as closing the `[lints.clippy]` block,
    so the "level = allow" line underneath was never scanned and the suppression sailed
    through uncaught. `pedantic_allowed_subtable_crate` carries the same `as`-cast defect as
    `pedantic_allowed_crate` (the inline-table spelling of the identical suppression, already
    covered by `test_run_mode_overrides_a_table_that_allows_pedantic_away` above), so this
    proves the new TOML-parse-based detector catches the sub-table spelling the old one missed,
    without regressing the inline spelling it already caught.
    """
    assert (
        _run("--run", str(FIXTURES_DIR / "pedantic_allowed_subtable_crate")).returncode
        == 1
    )


@requires_cargo
def test_run_mode_still_fails_a_pedantic_subtable_at_warn() -> None:
    """A `[lints.clippy.pedantic]` sub-table at `level = "warn"` must fail on the real defect.

    `pedantic_subtable_warn_crate` mirrors `pedantic_allowed_subtable_crate` exactly (same
    `[lints.clippy]` header followed by a `[lints.clippy.pedantic]` sub-table, same `as`-cast
    defect) except the sub-table sets `level = "warn"` rather than `"allow"` -- pedantic stays
    active through the manifest itself, with no override needed. This is not a suppression, so
    --run must keep failing it the same way `lints_table_violation_crate` already does for the
    inline spelling.
    """
    assert (
        _run("--run", str(FIXTURES_DIR / "pedantic_subtable_warn_crate")).returncode
        == 1
    )


@requires_cargo
def test_run_mode_honors_a_table_that_omits_the_pedantic_key_entirely() -> None:
    """A `[lints.clippy]` table with no `pedantic` key at all is still config-as-spec.

    `lints_table_no_pedantic_key_crate` declares only `must-use-candidate = allow` under
    `[lints.clippy]` -- no `pedantic` key in any spelling -- over the same `as`-cast defect
    used above. Per clippy's own defaults, an unmentioned pedantic-tier lint stays off without
    `-W clippy::pedantic` on the command line, so a table that never mentions pedantic must not
    trigger the override; --run must pass this crate exactly as rung 2's print-mode "config as
    spec" behavior would.
    """
    assert (
        _run(
            "--run", str(FIXTURES_DIR / "lints_table_no_pedantic_key_crate")
        ).returncode
        == 0
    )


def _assert_source_group_allow_caught(fixture: str) -> None:
    """Assert --run reports *fixture* as a source-level pedantic-group suppression.

    Asserted on the stderr message rather than the exit code alone. Every fixture below also
    carries a real pedantic defect, so exit 1 on its own would not distinguish "the probe found
    the attribute" from "clippy found the defect the attribute was hiding" -- and for the
    whitespace fixture it would not distinguish either from "rustfmt reformatted the attribute".
    """
    result = _run("--run", str(FIXTURES_DIR / fixture))
    assert result.returncode == 1, result.stderr
    assert SOURCE_SUPPRESSION_MESSAGE in result.stderr, result.stderr


@requires_cargo
def test_run_mode_catches_a_source_level_pedantic_group_allow() -> None:
    """The gap the manifest parse could not reach: `#![allow(clippy::pedantic)]` in the code.

    `_pedantic_group_status` reads Cargo.toml, so it never sees this. Nor can the manifest
    branch's fix apply: appending `-W clippy::pedantic` to the clippy command line does not beat
    a source attribute, which is why this is reported as a violation rather than overridden.
    `source_pedantic_allowed_crate` carries the same `as`-cast defect as `pedantic_only_crate`
    under a crate-level group allow, and before the source probe existed it passed --run clean.
    """
    _assert_source_group_allow_caught("source_pedantic_allowed_crate")


@requires_cargo
def test_run_mode_catches_the_expect_spelling_of_a_source_group_allow() -> None:
    """`#![expect(clippy::pedantic)]` silences the group exactly as `allow` does.

    The probe reads the level out of rustc's own diagnostic (`expect(clippy::pedantic)`) rather
    than assuming it, so both suppressing levels are matched and neither `warn` nor `deny` is.
    """
    _assert_source_group_allow_caught("source_pedantic_expected_crate")


@requires_cargo
def test_run_mode_catches_allow_warnings_as_a_group_suppression() -> None:
    """`#![allow(warnings)]` is the strictly broader hammer and is treated as the same violation.

    It silences pedantic together with every other warn-level lint, so scoping the check to the
    literal `clippy::pedantic` group would have left a one-word bypass sitting next to it.
    """
    _assert_source_group_allow_caught("source_allow_warnings_crate")


@requires_cargo
def test_run_mode_catches_a_group_allow_split_across_lines() -> None:
    """Whitespace and newlines inside the attribute change nothing: rustc does the parsing.

    A regex-based detector is what has to enumerate these; asking rustc's lint-level machinery
    does not, because the attribute is already parsed by the time the diagnostic is emitted.
    """
    _assert_source_group_allow_caught("source_pedantic_split_crate")


@requires_cargo
def test_run_mode_catches_a_group_allow_inside_a_lint_list() -> None:
    """`#![allow(clippy::nursery, clippy::pedantic)]` emits one diagnostic per forbidden lint.

    Only the pedantic entry matches; the nursery entry is not forbidden and so is never
    reported at all.
    """
    _assert_source_group_allow_caught("source_pedantic_list_crate")


@requires_cargo
def test_run_mode_catches_an_outer_group_allow_on_an_item() -> None:
    """`#[allow(...)]` (outer, on an item) counts, not only `#![allow(...)]` (inner).

    The rule is about the pedantic *group*, not about the scope the group allow is pinned to. A
    group allow is never the "narrowest possible scope" section 4 rule 1 asks for, and exempting
    the outer spelling would mean a defect could be hidden by moving it into a function and
    annotating that -- or by annotating `mod`, which is crate-wide in all but name.
    """
    _assert_source_group_allow_caught("source_pedantic_outer_item_crate")


@requires_cargo
def test_run_mode_catches_an_inner_group_allow_in_an_inline_module() -> None:
    """A module-level inner attribute is caught the same way a crate-level one is.

    `source_pedantic_inline_mod_crate` is the case a crate-root-only check would miss: the
    attribute sits inside `pub mod inner { ... }`, and the defect it hides is inside that module.
    """
    _assert_source_group_allow_caught("source_pedantic_inline_mod_crate")


@requires_cargo
def test_run_mode_catches_a_group_allow_behind_cfg_attr() -> None:
    """`#![cfg_attr(all(), allow(clippy::pedantic))]` is expanded before lint levels are built.

    The probe sees the attribute cfg expansion actually produced, so a `cfg_attr` wrapper buys
    nothing. A configuration that does not apply produces no attribute and so no diagnostic --
    which is correct, because it also suppresses nothing.
    """
    _assert_source_group_allow_caught("source_pedantic_cfg_attr_crate")


@requires_cargo
def test_run_mode_catches_a_macro_generated_group_allow() -> None:
    """An attribute produced by macro expansion is caught; no source text spells it in place.

    This is the case that most clearly separates asking rustc from matching source text:
    `source_pedantic_macro_crate` writes the attribute once inside a `macro_rules!` body, and
    the attribute that actually governs `widen` exists only after expansion.
    """
    _assert_source_group_allow_caught("source_pedantic_macro_crate")


@requires_cargo
def test_run_mode_catches_a_raw_identifier_group_allow() -> None:
    """`#![allow(clippy::r#pedantic)]` resolves to the same lint and is reported under its name.

    rustc normalizes the raw identifier away before emitting the diagnostic, so the probe
    matches `allow(clippy::pedantic)` without knowing raw identifiers exist.
    """
    _assert_source_group_allow_caught("source_pedantic_raw_ident_crate")


@requires_cargo
def test_run_mode_ignores_the_attribute_text_in_comments_and_string_literals() -> None:
    """Attribute text that is not an attribute must not trip the check.

    `source_pedantic_decoy_crate` puts `#![allow(clippy::pedantic)]` in a module doc comment, a
    line comment, a nested block comment, a doc comment on an item, a normal string literal, and
    a raw string literal (which also holds `#![allow(warnings)]` and the `expect` spelling). Its
    code is clean under pedantic, so --run must pass it. Nothing special-cases comments or
    strings: rustc never reports them as lint attributes in the first place, exactly as the TOML
    parse never sees a comment as lint data.
    """
    assert (
        _run("--run", str(FIXTURES_DIR / "source_pedantic_decoy_crate")).returncode == 0
    )


@requires_cargo
def test_run_mode_leaves_a_narrow_per_lint_source_allow_alone() -> None:
    """A narrow per-lint source allow is config-as-spec and stays untouched.

    `source_narrow_allow_crate` allows `clippy::cast_lossless` and `clippy::must_use_candidate`
    by name over code that trips exactly those two, and must pass. This is the property that
    ruled out `--force-warn clippy::pedantic` as the mechanism: force-warn would beat the
    source-level group allow, but it would beat this crate's two named allows with it and fail a
    crate the design deliberately protects. The probe distinguishes them because rustc's
    diagnostic names the lint that was allowed.
    """
    assert (
        _run("--run", str(FIXTURES_DIR / "source_narrow_allow_crate")).returncode == 0
    )


@requires_cargo
def test_run_mode_does_not_mistake_a_source_deny_or_warn_for_a_suppression() -> None:
    """Raising the group's level in source is not suppressing it.

    `source_pedantic_active_crate` carries `#![deny(clippy::pedantic)]` at the crate root and
    `#![warn(clippy::pedantic)]` in an inline module over clean code. The probe reads the level
    from the diagnostic head (`warn(clippy::pedantic)` versus `allow(clippy::pedantic)`), so
    neither matches; a check that keyed on the lint name alone would fail this crate.
    """
    assert (
        _run("--run", str(FIXTURES_DIR / "source_pedantic_active_crate")).returncode
        == 0
    )


def _stub_project(tmp_path: Path, *, source: str) -> Path:
    """Write a minimal crate whose manifest declares no lints table."""
    crate = tmp_path / "crate"
    (crate / "src").mkdir(parents=True)
    (crate / "Cargo.toml").write_text(
        '[package]\nname = "stub"\nversion = "0.0.0"\nedition = "2024"\n'
        'publish = false\n\n[lib]\npath = "src/lib.rs"\n',
        encoding="utf-8",
    )
    (crate / "src" / "lib.rs").write_text(source, encoding="utf-8")
    return crate


def _stub_bin(tmp_path: Path, *, with_python: bool) -> Path:
    """Build a PATH directory holding a silent stub cargo and nothing else optional.

    The stub cargo exits 0 and prints nothing, which stands in for "cargo ran but the probe
    produced no diagnostics stream". Every external command resolve_gate.sh runs is symlinked
    in -- bash, grep, and optionally python3 -- so a PATH set to this directory alone is a
    faithful "no python3 on this host" rather than a host missing coreutils, which would fail
    for an unrelated reason.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    cargo = bin_dir / "cargo"
    cargo.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    cargo.chmod(0o755)
    tools = ["bash", "grep"]
    if with_python:
        tools.append("python3")
    for tool in tools:
        real = shutil.which(tool)
        assert real is not None, f"test host has no {tool}"
        (bin_dir / tool).symlink_to(real)
    return bin_dir


def _run_with_path(bin_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(bin_dir / "bash"), str(GATE), *args],
        capture_output=True,
        text=True,
        env={"PATH": str(bin_dir)},
        check=False,
    )


def test_run_mode_reports_could_not_run_when_the_probe_never_completes(
    tmp_path: Path,
) -> None:
    """No build-finished event means the probe did not run -- exit 2, never a silent pass.

    The stub cargo exits 0 and emits nothing, so every other step of --run "succeeds" and the
    only thing standing between this crate and a clean exit 0 is the probe refusing to guess.
    The crate's source mentions `pedantic` (in a comment), so the fast path cannot rule the
    question out, which is exactly when the answer has to come from the probe or not at all.
    This mirrors the manifest branch's parse-unavailable rule: defaulting to "clean" would pass
    a crate this script never actually read.
    """
    crate = _stub_project(tmp_path, source="// mentions pedantic\npub fn f() {}\n")
    bin_dir = _stub_bin(tmp_path, with_python=True)
    result = _run_with_path(bin_dir, "--run", str(crate))
    assert result.returncode == 2, result.stderr
    assert "did not complete" in result.stderr


def test_run_mode_reports_could_not_run_when_python3_is_missing_for_the_probe(
    tmp_path: Path,
) -> None:
    """No python3 to read cargo's JSON, and a source that could carry the attribute -- exit 2.

    Same refusal-to-guess rule as the manifest branch's "need python3 with tomllib" exit, and
    reached the same way: the fast path could not rule the question out, so the script says it
    could not run rather than defaulting in either direction.
    """
    crate = _stub_project(tmp_path, source="// mentions pedantic\npub fn f() {}\n")
    bin_dir = _stub_bin(tmp_path, with_python=False)
    result = _run_with_path(bin_dir, "--run", str(crate))
    assert result.returncode == 2, result.stderr
    assert "need python3" in result.stderr


def test_run_mode_needs_no_python3_when_no_source_mentions_the_group(
    tmp_path: Path,
) -> None:
    """The probe adds no hard dependency to a project that has no source-level suppression.

    A crate whose .rs files never contain the substring `pedantic` or `warnings` cannot spell
    either attribute, so the probe is skipped entirely: no second clippy invocation and no
    python3 needed. This mirrors `_pedantic_group_status`'s `grep -q lints` fast path, which
    keeps python3 optional for manifests that cannot carry a lints table. Both tests above use
    the identical stub host and differ only in whether the source mentions the group, so this
    pins the fast path itself rather than some unrelated tolerance.
    """
    crate = _stub_project(tmp_path, source="pub fn f() {}\n")
    bin_dir = _stub_bin(tmp_path, with_python=False)
    result = _run_with_path(bin_dir, "--run", str(crate))
    assert result.returncode == 0, result.stderr
