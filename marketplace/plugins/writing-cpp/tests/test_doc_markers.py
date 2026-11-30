"""The doc-example marker parser rejects every malformed marker and hides only a prefix."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from conftest import FIXTURES_DIR
from cpp_doc_markers import MarkerError, parse_document

if TYPE_CHECKING:
    from pathlib import Path

SAMPLE = FIXTURES_DIR / "doc_markers" / "sample.md"


def _doc(tmp_path: Path, text: str, frontmatter: str = "") -> Path:
    path = tmp_path / "cpp-sample.md"
    _ = path.write_text(f"{frontmatter}# T\n\n{text}", encoding="utf-8")
    return path


def _block(*lines: str) -> str:
    return "```cpp\n" + "\n".join(lines) + "\n```\n"


def test_sample_document_parses_every_kind() -> None:
    examples = parse_document(SAMPLE)
    assert {example.kind for example in examples} == {
        "good",
        "bad-gate",
        "bad-behavior",
        "illustrative",
    }
    assert [example.index for example in examples] == list(range(len(examples)))
    by_slug = {example.slug: example for example in examples}
    assert by_slug["small_program"].std == 17
    assert by_slug["sum_program"].std == 20
    assert by_slug["ugly_layout"].gate == "format"
    assert by_slug["heap_overflow"].sanitizer == "asan"


def test_missing_marker_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, _block("int x = 1;")))


def test_duplicate_modifier_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, _block("// good std=17 std=20", "int x;")))
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, _block("// good slug=a slug=b", "int x;")))


@pytest.mark.parametrize("std", ["03", "10", "21", "99", "c++20", ""])
def test_std_must_be_in_the_known_set(tmp_path: Path, std: str) -> None:
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, _block(f"// good std={std}", "int x;")))


@pytest.mark.parametrize("std", [11, 14, 17, 20, 23, 26])
def test_every_known_std_is_accepted(tmp_path: Path, std: int) -> None:
    (example,) = parse_document(_doc(tmp_path, _block(f"// good std={std}", "int x;")))
    assert example.std == std


@pytest.mark.parametrize("fence", ["```cpp,ignore", "```c++", "```cpp title=x"])
def test_cpp_ignore_info_string_is_rejected(tmp_path: Path, fence: str) -> None:
    text = f"{fence}\n// good\nint x;\n```\n"
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, text))


def test_hidden_prefix_uses_slash_slash_tilde(tmp_path: Path) -> None:
    (example,) = parse_document(
        _doc(
            tmp_path,
            _block("// good", "//~ #include <string>", "//~ using S = int;", "S x;"),
        )
    )
    assert example.hidden == "#include <string>\nusing S = int;"
    assert example.body == "S x;"


def test_double_tilde_escapes_a_visible_line(tmp_path: Path) -> None:
    (example,) = parse_document(
        _doc(tmp_path, _block("// good", "//~~ shown comment", "int x;"))
    )
    assert example.hidden == ""
    assert example.body == "//~ shown comment\nint x;"


def test_hidden_line_after_visible_content_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, _block("// good", "int x;", "//~ int y;")))


def test_include_line_is_not_hidden(tmp_path: Path) -> None:
    (example,) = parse_document(
        _doc(tmp_path, _block("// good", "#include <string>", "std::string s;"))
    )
    assert example.hidden == ""
    assert example.body.splitlines()[0] == "#include <string>"


def test_bad_gate_requires_a_gate_layer(tmp_path: Path) -> None:
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, _block("// bad-gate", "int x;")))
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, _block("// bad-gate gate=linker", "int x;")))
    (example,) = parse_document(
        _doc(tmp_path, _block("// bad-gate gate=tidy", "int x;"))
    )
    assert example.gate == "tidy"


def test_modifiers_may_appear_in_any_order(tmp_path: Path) -> None:
    (example,) = parse_document(
        _doc(
            tmp_path,
            _block("// bad-behavior sanitizer=ubsan slug=zed std=23", "int x;"),
        )
    )
    assert (example.std, example.slug, example.sanitizer) == (23, "zed", "ubsan")


def test_gate_and_sanitizer_only_on_their_kinds(tmp_path: Path) -> None:
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, _block("// good gate=tidy", "int x;")))
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, _block("// good sanitizer=asan", "int x;")))
    with pytest.raises(MarkerError):
        _ = parse_document(
            _doc(tmp_path, _block("// bad-behavior sanitizer=msan", "int x;"))
        )


def test_malformed_slug_and_duplicate_slug_are_errors(tmp_path: Path) -> None:
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, _block("// good slug=Bad-Slug", "int x;")))
    two = _block("// good slug=same", "int x;") + _block("// good slug=same", "int y;")
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, two))


def test_unterminated_fence_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(MarkerError):
        _ = parse_document(_doc(tmp_path, "```cpp\n// good\nint x;\n"))


def test_frontmatter_sets_default_std(tmp_path: Path) -> None:
    text = _block("// good", "int x;") + _block("// good std=14", "int y;")
    first, second = parse_document(
        _doc(tmp_path, text, frontmatter='---\nexample_cpp_std: "23"\n---\n')
    )
    assert (first.std, second.std) == (23, 14)


def test_frontmatter_std_outside_the_set_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(MarkerError):
        _ = parse_document(
            _doc(
                tmp_path,
                _block("// good", "int x;"),
                frontmatter='---\nexample_cpp_std: "21"\n---\n',
            )
        )


def test_default_slug_is_derived_from_document_and_index(tmp_path: Path) -> None:
    (example,) = parse_document(_doc(tmp_path, _block("// good", "int x;")))
    assert example.slug == "cpp_sample_0"
    assert example.doc == "cpp-sample.md"
