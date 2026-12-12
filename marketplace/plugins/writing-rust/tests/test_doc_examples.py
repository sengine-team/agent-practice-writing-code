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
_CLIPPY_TOML: Final = SKILL_DIR / "clippy.toml"
_HAS_MAIN_RE: Final = re.compile(r"\bfn\s+main\s*\(")
_DOC_FENCE_OPEN_RE: Final = re.compile(r"^\s*//[!/]\s*```", re.MULTILINE)


def _has_doctest(body: str) -> bool:
    return bool(_DOC_FENCE_OPEN_RE.search(body))


class CrateNameCollisionError(ValueError):
    """Two distinct documents normalize to the same crate-name stem."""


def assemble(example: DocExample) -> tuple[str, str]:
    body = "\n".join([*example.hidden, example.body])
    if _HAS_MAIN_RE.search(example.body):
        return "main.rs", body
    return "lib.rs", body


def _crate_stem(doc: str) -> str:
    return doc.removesuffix(".md").replace("-", "_")


def _crate_name(example: DocExample) -> str:
    if example.slug is not None:
        return example.slug
    return f"{_crate_stem(example.doc)}_{example.index}"


def _check_unique_crate_names(examples: list[DocExample]) -> None:
    name_to_doc: dict[str, str] = {}
    for example in examples:
        name = _crate_name(example)
        if name in name_to_doc:
            seen = name_to_doc[name]
            raise CrateNameCollisionError(
                f"crate-name collision: {seen!r} and {example.doc!r} both "
                f"resolve to the crate name {name!r}"
            )
        name_to_doc[name] = example.doc


def _crate(workspace: Path, example: DocExample) -> Path:
    name = _crate_name(example)
    crate = workspace / "crates" / name
    (crate / "src").mkdir(parents=True, exist_ok=True)
    manifest = (
        f'[package]\nname = "{name}"\nversion = "0.0.0"\n'
        f'edition = "{example.edition}"\npublish = false\n\n'
    ) + STRICT_LINTS.read_text(encoding="utf-8")
    (crate / "Cargo.toml").write_text(manifest, encoding="utf-8")
    (crate / "clippy.toml").write_text(
        _CLIPPY_TOML.read_text(encoding="utf-8"), encoding="utf-8"
    )
    filename, source = assemble(example)
    (crate / "src" / filename).write_text(source, encoding="utf-8")
    return crate


def _examples() -> list[DocExample]:
    examples = [example for doc in SHIPPED for example in parse_document(doc)]
    _check_unique_crate_names(examples)
    return examples


def _has_syntax_error(check_json: str) -> bool:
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
    one = DocExample("rust-collide-one.md", 0, "good", "2024", "fn main() {}", ())
    two = DocExample("rust-collide_one.md", 0, "good", "2024", "fn main() {}", ())
    with pytest.raises(CrateNameCollisionError):
        _check_unique_crate_names([one, two])


def test_crate_name_collision_across_duplicate_slugs_is_an_error() -> None:
    one = DocExample(
        "rust-slug-one.md", 0, "good", "2024", "fn main() {}", (), slug="shared_name"
    )
    two = DocExample(
        "rust-slug-two.md", 5, "good", "2024", "fn main() {}", (), slug="shared_name"
    )
    with pytest.raises(CrateNameCollisionError) as excinfo:
        _check_unique_crate_names([one, two])
    assert "rust-slug-one.md" in str(excinfo.value)
    assert "rust-slug-two.md" in str(excinfo.value)


def test_crate_name_collision_between_slug_and_index_is_an_error() -> None:
    one = DocExample("rust-mixed-one.md", 0, "good", "2024", "fn main() {}", ())
    two = DocExample(
        "rust-mixed-two.md",
        0,
        "good",
        "2024",
        "fn main() {}",
        (),
        slug="rust_mixed_one_0",
    )
    with pytest.raises(CrateNameCollisionError) as excinfo:
        _check_unique_crate_names([one, two])
    assert "rust-mixed-one.md" in str(excinfo.value)
    assert "rust-mixed-two.md" in str(excinfo.value)


def test_generated_manifest_carries_the_shipped_lints_table(
    example_workspace: Path,
) -> None:
    example = DocExample(
        "rust-lint-table-check.md", 0, "good", "2024", "fn main() {}", ()
    )
    crate = _crate(example_workspace, example)
    manifest_text = (crate / "Cargo.toml").read_text(encoding="utf-8")
    assert STRICT_LINTS.read_text(encoding="utf-8") in manifest_text
    assert (crate / "clippy.toml").read_text(
        encoding="utf-8"
    ) == _CLIPPY_TOML.read_text(encoding="utf-8")


def _clippy_with_manifest_table(manifest: str) -> tuple[str, ...]:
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
    example = DocExample(
        doc="rust-doctest-regression-check.md",
        index=0,
        kind="good",
        edition="2024",
        body=(
            "/// Adds one to `value`.\n///\n/// ```\n"
            "/// # use rust_doctest_regression_check_0::add_one;\n"
            "/// assert_eq!(add_one(1), 3);\n/// ```\n"
            "pub fn add_one(value: i32) -> i32 {\n    value + 1\n}\n"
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
