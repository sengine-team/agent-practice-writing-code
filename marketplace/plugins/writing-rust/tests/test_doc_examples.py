"""Every marked block in a shipped document asserts what its marker claims."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Final

import pytest
from conftest import SKILL_DIR, STRICT_LINTS, requires_cargo, run_cargo
from rust_doc_markers import DocExample, parse_document

if TYPE_CHECKING:
    from pathlib import Path

SHIPPED = sorted(SKILL_DIR.glob("rust-*.md"))

# A real `fn main` definition, not a substring match: "fn main" alone would also
# match a helper named `main_helper`, wrongly concluding the block already has an
# entry point and leaving it unwrapped -- which then fails to compile with
# "`main` function not found" for a reason that has nothing to do with the
# example itself.
_HAS_MAIN_RE: Final = re.compile(r"\bfn\s+main\s*\(")

# A `///` or `//!` line opening a triple-backtick fence is what rustdoc itself
# treats as a compiled example: an unattributed fence like this is a doctest by
# default, and `cargo test --doc` executes it. `clippy` never does -- it walks
# the crate's lib/bin/test/bench targets, and a doctest is none of those, so a
# `good` or `bad-behavior` block that only ever runs through clippy could carry
# a doctest asserting something false and still pass this harness. This is
# exactly the gap `rust-testing.md` itself documents, and it shipped a doctest
# that failed to compile before this check existed to catch it.
_DOC_FENCE_OPEN_RE: Final = re.compile(r"^\s*//[!/]\s*```", re.MULTILINE)


def _has_doctest(body: str) -> bool:
    """Return whether *body* contains a rustdoc fenced code example.

    Matching only the fence-opening line, not trying to enumerate every
    fence-attribute spelling rustdoc accepts (`ignore`, `no_run`, a language
    other than Rust, and so on), is deliberately narrow: it is exactly the
    shape every doctest in this plugin's shipped documents actually uses, an
    unattributed ```` ``` ```` fence that rustdoc always compiles and runs by
    default. A document that later adds an `ignore`d or `no_run` example would
    still trigger this check and pay for a `cargo test --doc` run that finds
    nothing to assert against -- a false positive that costs time, never a
    false negative that lets a broken doctest through unnoticed.
    """
    return bool(_DOC_FENCE_OPEN_RE.search(body))


class CrateNameCollisionError(ValueError):
    """Two distinct documents normalize to the same crate-name stem."""


def assemble(example: DocExample) -> tuple[str, str]:
    """Return the (source filename, source text) that makes *example* compilable.

    A block that carries an explicit `fn main` is a binary crate: its body goes
    into ``src/main.rs`` verbatim, unwrapped. A block with no `fn main` is a
    *library* crate instead: its body goes into ``src/lib.rs`` at module scope,
    not synthetically wrapped in a function body.

    Wrapping used to be the rule for every fragment without a `fn main`, but
    that broke item-only examples: a lone `pub trait` or `pub struct` nested
    inside a synthetic `fn main` becomes block-scoped, and because nothing in
    the block calls it, `dead_code` fires under the deny-warnings gate -- a
    failure that has nothing to do with the example and would not happen at
    module scope, where a `pub` item is part of the crate's public surface and
    dead-code analysis leaves it alone. Building item-only fragments as a
    library crate at module scope removes that false failure entirely, without
    weakening the gate: an unused `use` at module scope in a lib crate still
    trips `unused_imports`, so a genuinely unused import in a shipped example
    still fails, exactly as it should.

    A statement-style fragment -- one that needs a function body to make sense,
    like a bare `let` or a `println!` call -- is not a valid module-scope item,
    so it must carry its own explicit, visible `fn main` in the document. That
    is a constraint on how such examples are written, not something this
    function papers over.
    """
    body = "\n".join([*example.hidden, example.body])
    if _HAS_MAIN_RE.search(example.body):
        return "main.rs", body
    return "lib.rs", body


def _crate_stem(doc: str) -> str:
    """Return the crate-name stem for *doc*, without proving it is unique.

    Replacing "-" with "_" and dropping ".md" turns a hyphenated document name
    like "rust-error-handling.md" into the valid Rust identifier
    "rust_error_handling". This transform is not injective: "rust-collide-one.md"
    and "rust-collide_one.md" both normalize to "rust_collide_one", because a
    hyphen and a literal underscore become indistinguishable once normalized.
    This function does not guard against that collision -- `_check_unique_stems`
    does, once, over the whole document set, before any crate is built for any
    document.
    """
    return doc.removesuffix(".md").replace("-", "_")


def _crate_name(example: DocExample) -> str:
    """Return the crate name for *example*.

    A block that declares `slug=` gets that slug as its crate name, verbatim,
    so the name is stable regardless of the block's position in the document
    -- inserting an earlier block never moves it. A block with no slug falls
    back to the stem-plus-index name it always had, distinct from every other
    block in the same document by the block index.

    Distinct from every block in every other shipped document only because
    `_check_unique_crate_names` has already verified, once, over the whole
    document set, that no two distinct blocks resolve to the same crate name
    -- this function alone does not and cannot prove that on its own.
    """
    if example.slug is not None:
        return example.slug
    return f"{_crate_stem(example.doc)}_{example.index}"


def _check_unique_crate_names(examples: list[DocExample]) -> None:
    """Raise if two blocks in *examples* resolve to the same crate name.

    A silent disambiguation (appending a hash, say) would hide a real authoring
    mistake. This check covers every way two blocks can collide: two document
    stems differing only by a hyphen versus an underscore (an index-derived
    collision), two blocks in different documents declaring the same explicit
    `slug=` (a slug collision), or a slug that happens to match another
    block's index-derived name (a mixed collision). Whichever it is, a reader
    -- or another test run under a different execution order -- deserves to be
    told which two documents collided and under which crate name, not have the
    collision papered over.
    """
    name_to_doc: dict[str, str] = {}
    for example in examples:
        name = _crate_name(example)
        if name in name_to_doc:
            seen = name_to_doc[name]
            msg = (
                f"crate-name collision: {seen!r} and {example.doc!r} both "
                f"resolve to the crate name {name!r}; rename one of the two "
                f"documents, or give one block a distinct slug=, so they no "
                f"longer collide"
            )
            raise CrateNameCollisionError(msg)
        name_to_doc[name] = example.doc


def _shipped_lints_table() -> str:
    """Return the `[lints.clippy]` fragment this plugin ships, read fresh from disk.

    Read from `STRICT_LINTS` at call time rather than copied into this file, so a
    future edit to either the shipped table or this test cannot silently drift
    apart from the other: whatever `strict-lints.toml` says a shipped crate's
    gate looks like is exactly what every generated example crate gets too.
    """
    return STRICT_LINTS.read_text(encoding="utf-8")


def _crate(workspace: Path, example: DocExample) -> Path:
    name = _crate_name(example)
    crate = workspace / "crates" / name
    (crate / "src").mkdir(parents=True, exist_ok=True)
    manifest = (
        f'[package]\nname = "{name}"\nversion = "0.0.0"\n'
        f'edition = "{example.edition}"\npublish = false\n\n'
    ) + _shipped_lints_table()
    (crate / "Cargo.toml").write_text(manifest, encoding="utf-8")
    filename, source = assemble(example)
    (crate / "src" / filename).write_text(source, encoding="utf-8")
    return crate


def _examples() -> list[DocExample]:
    examples = [example for doc in SHIPPED for example in parse_document(doc)]
    _check_unique_crate_names(examples)
    return examples


def _has_syntax_error(check_json: str) -> bool:
    """Return whether *check_json* (``cargo check --message-format=json`` stdout)
    contains a parser-level error.

    A parse-time syntax error carries no rustc error code; every semantic
    diagnostic -- an unresolved name, a type mismatch, and so on -- carries an
    "Exxxx" code. An ``illustrative`` block is deliberately allowed to reference
    names or types it never defines, so it is allowed to fail with coded
    semantic errors; what it is not allowed to do is fail to parse as Rust at
    all, which is what an uncoded "error" diagnostic means. Checking the
    ``code`` field this way is what makes the check about syntax rather than
    about the substring "expected", which several genuine parser errors (an
    unclosed delimiter, for instance) never contain. This holds the same way
    whether the crate under check is a binary or a library: rustc's parser does
    not know or care which crate-type it is parsing when it emits a diagnostic.
    """
    for line in check_json.splitlines():
        if not line:
            continue
        message = json.loads(line)
        if message.get("reason") != "compiler-message":
            continue
        diagnostic = message["message"]
        if diagnostic["level"] == "error" and diagnostic.get("code") is None:
            return True
    return False


def test_shipped_docs_parse() -> None:
    if not SHIPPED:
        pytest.skip("no reference documents shipped yet")
    assert _examples()


def test_crate_name_collision_across_hyphen_and_underscore_is_an_error() -> None:
    """Two documents differing only by '-' vs '_' must not collide silently."""
    one = DocExample(
        doc="rust-collide-one.md",
        index=0,
        kind="good",
        edition="2024",
        body="fn main() {}",
        hidden=(),
    )
    two = DocExample(
        doc="rust-collide_one.md",
        index=0,
        kind="good",
        edition="2024",
        body="fn main() {}",
        hidden=(),
    )
    with pytest.raises(CrateNameCollisionError):
        _check_unique_crate_names([one, two])


def test_crate_name_collision_across_duplicate_slugs_is_an_error() -> None:
    """Two documents declaring the same `slug=` must not collide silently."""
    one = DocExample(
        doc="rust-slug-one.md",
        index=0,
        kind="good",
        edition="2024",
        body="fn main() {}",
        hidden=(),
        slug="shared_name",
    )
    two = DocExample(
        doc="rust-slug-two.md",
        index=5,
        kind="good",
        edition="2024",
        body="fn main() {}",
        hidden=(),
        slug="shared_name",
    )
    with pytest.raises(CrateNameCollisionError) as excinfo:
        _check_unique_crate_names([one, two])
    assert "rust-slug-one.md" in str(excinfo.value)
    assert "rust-slug-two.md" in str(excinfo.value)


def test_crate_name_collision_between_slug_and_index_is_an_error() -> None:
    """A slug that happens to match another block's index-derived name collides too."""
    one = DocExample(
        doc="rust-mixed-one.md",
        index=0,
        kind="good",
        edition="2024",
        body="fn main() {}",
        hidden=(),
    )
    two = DocExample(
        doc="rust-mixed-two.md",
        index=0,
        kind="good",
        edition="2024",
        body="fn main() {}",
        hidden=(),
        slug="rust_mixed_one_0",
    )
    with pytest.raises(CrateNameCollisionError) as excinfo:
        _check_unique_crate_names([one, two])
    assert "rust-mixed-one.md" in str(excinfo.value)
    assert "rust-mixed-two.md" in str(excinfo.value)


def test_generated_manifest_carries_the_shipped_lints_table(
    example_workspace: Path,
) -> None:
    """Every generated crate's Cargo.toml carries the shipped `[lints.clippy]` table.

    Without this, a generated crate is gated only by whatever bare CLI flags a
    test passes it, which is stricter than the gate this plugin ships to real
    projects: it omits the `must-use-candidate` allow entry `strict-lints.toml`
    grants for a reason recorded in
    `docs/measurements/2026-08-21-clippy-levels.md`. Comparing against
    `STRICT_LINTS`'s own text, not a copy of it, is what lets this test catch a
    future edit that changes what `_crate` injects, a future edit that changes
    the shipped table, or the two silently drifting apart.
    """
    example = DocExample(
        doc="rust-lint-table-check.md",
        index=0,
        kind="good",
        edition="2024",
        body="fn main() {}",
        hidden=(),
    )
    crate = _crate(example_workspace, example)
    manifest_text = (crate / "Cargo.toml").read_text(encoding="utf-8")
    assert STRICT_LINTS.read_text(encoding="utf-8") in manifest_text


def _clippy_with_manifest_table(manifest: str) -> tuple[str, ...]:
    """Return the clippy invocation for a crate whose manifest carries `[lints.clippy]`.

    Cargo lets command-line `-W`/`-D`/`-A` flags override a manifest's `[lints]`
    table regardless of the table's own declared priority, so re-passing
    `-W clippy::pedantic` on the command line here would silence the very table
    `_crate` just injected -- exactly the trap `resolve_gate.sh`'s own rung-2
    branch already avoids by dropping that flag once a `[lints.clippy]` table is
    present and keeping only `-D warnings`. This mirrors that rung exactly, so a
    generated example crate is gated the same way a real project pasting
    `strict-lints.toml` into its own `Cargo.toml` would be -- `--all-targets
    --all-features` included, matching `resolve_gate.sh`'s rung-2 command
    verbatim, so code that only exists under `#[cfg(test)]` is actually compiled
    and checked rather than silently skipped.
    """
    return (
        "clippy",
        "--manifest-path",
        manifest,
        "--all-targets",
        "--all-features",
        "--",
        "-D",
        "warnings",
    )


@requires_cargo
@pytest.mark.parametrize("example", _examples(), ids=lambda e: f"{e.doc}:{e.index}")
def test_marker_matches_reality(example: DocExample, example_workspace: Path) -> None:
    crate = _crate(example_workspace, example)
    manifest = str(crate / "Cargo.toml")
    if example.kind == "illustrative":
        result = run_cargo(
            "check", "--manifest-path", manifest, "--message-format=json"
        )
        assert not _has_syntax_error(result.stdout), result.stdout
        return
    result = run_cargo(*_clippy_with_manifest_table(manifest))
    if example.kind == "bad-gate":
        assert result.returncode != 0, "bad-gate block passed the gate"
        return
    assert result.returncode == 0, result.stderr
    if _has_doctest(example.body):
        doctest_result = run_cargo("test", "--doc", "--manifest-path", manifest)
        assert doctest_result.returncode == 0, (
            doctest_result.stdout + doctest_result.stderr
        )


@requires_cargo
def test_broken_doctest_fails_the_doc_test_check(example_workspace: Path) -> None:
    """A `good` block's failing doctest must fail `cargo test --doc`, independent
    of whatever the shipped documents currently say.

    Regression guard for the gap `rust-testing.md` shipped into once: clippy
    passes a `good` block by compiling only the surrounding function, never the
    fenced example inside its doc comment, so a doctest asserting something
    false could sit in a shipped `good` block and this harness would still call
    the block sound. This crate's doctest asserts `add_one(1) == 3`, which is
    false, so the added `cargo test --doc` step above must fail here -- proving
    that step is not vacuous, rather than trusting that it merely runs.
    """
    example = DocExample(
        doc="rust-doctest-regression-check.md",
        index=0,
        kind="good",
        edition="2024",
        body=(
            "/// Adds one to `value`.\n"
            "///\n"
            "/// ```\n"
            "/// # use rust_doctest_regression_check_0::add_one;\n"
            "/// assert_eq!(add_one(1), 3);\n"
            "/// ```\n"
            "pub fn add_one(value: i32) -> i32 {\n"
            "    value + 1\n"
            "}\n"
        ),
        hidden=(),
    )
    assert _has_doctest(example.body)
    crate = _crate(example_workspace, example)
    manifest = str(crate / "Cargo.toml")
    clippy_result = run_cargo(*_clippy_with_manifest_table(manifest))
    assert clippy_result.returncode == 0, clippy_result.stderr
    doctest_result = run_cargo("test", "--doc", "--manifest-path", manifest)
    assert doctest_result.returncode != 0, (
        "a doctest asserting a false equality must fail `cargo test --doc`"
    )
