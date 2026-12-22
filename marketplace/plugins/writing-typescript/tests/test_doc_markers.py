"""Tests for executable TypeScript documentation examples."""

from __future__ import annotations

from pathlib import Path

import pytest
from doc_markers import MarkerError, Toolchain, parse_document

FIXTURE = Path(__file__).parent / "fixtures/doc_markers/sample.md"


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "examples.md"
    path.write_text(text, encoding="utf-8")
    return path


def _document(*, toolchain: str, proofs: str, blocks: str) -> str:
    return (
        f"---\nexample_toolchain:\n{toolchain}example_proofs:\n{proofs}---\n\n{blocks}"
    )


def _toolchain(*, test_runner: str = "vitest@3.2.4", dependencies: str = "") -> str:
    return (
        '  node: "22.16.0"\n'
        '  typescript: "6.0.3"\n'
        '  eslint: "10.8.1"\n'
        '  typescript_eslint: "8.67.0"\n'
        f'  test_runner: "{test_runner}"\n'
        "  dependencies:\n"
        f"{dependencies}"
    )


def test_parses_fixture_in_document_order_with_source_lines() -> None:
    examples = parse_document(FIXTURE)

    assert [example.kind for example in examples] == [
        "good",
        "bad-gate",
        "bad-behavior",
        "illustrative",
    ]
    assert [example.line for example in examples] == [18, 23, 29, 36]
    assert all(example.path == FIXTURE for example in examples)
    assert examples[1].diagnostic == "eslint:@typescript-eslint/no-floating-promises"
    assert examples[2].proof is not None
    assert examples[2].proof.file == "tests/behaviour.test.ts"
    assert examples[3].reason == "The surrounding tutorial omits unrelated setup."


def test_toolchain_is_exact_and_dependencies_are_immutable() -> None:
    examples = parse_document(FIXTURE)
    toolchain = examples[0].toolchain

    assert isinstance(toolchain, Toolchain)
    assert toolchain.node == "22.16.0"
    assert toolchain.test_runner == "vitest@3.2.4"
    assert dict(toolchain.dependencies) == {"@testing-library/react": "16.3.0"}
    assert not hasattr(toolchain.dependencies, "__setitem__")


def test_non_typescript_fences_are_ignored(tmp_path: Path) -> None:
    document = _document(
        toolchain=_toolchain(),
        proofs="",
        blocks=(
            "```\nno language is still ignored\n```\n\n"
            "```json title=ignored\nnot a marker\n```  \n\n"
            "```cts\n// example: good\nexport {};\n```\n"
        ),
    )

    assert [
        example.language for example in parse_document(_write(tmp_path, document))
    ] == ["cts"]


def test_indented_backticks_do_not_close_a_typescript_fence(tmp_path: Path) -> None:
    document = _document(
        toolchain=_toolchain(),
        proofs="",
        blocks="```ts\n// example: good\n  ```\nexport {};\n```\n",
    )

    examples = parse_document(_write(tmp_path, document))

    assert len(examples) == 1
    assert "  ```" in examples[0].body


@pytest.mark.parametrize(
    ("block", "line", "message"),
    [
        ("```ts\nconst missing = true;\n```\n", 12, "first nonblank line"),
        ("```ts\n// example: good\n// reason: no\n```\n", 12, "does not allow reason"),
        (
            "```ts\n// example: bad-gate\n// expect-diagnostic: eslint:rule\n// expect-diagnostic: tsc:TS1\n```\n",
            12,
            "exactly one",
        ),
        (
            "```ts\n// example: bad-behavior\n// example-id: duplicate\n// expect-proof: missing\n```\n",
            12,
            "unknown proof",
        ),
        (
            "```ts\n// example: good\n// example: good\n```\n",
            12,
            "unknown marker line",
        ),
        (
            "```ts\n// example: illustrative\n// reason: \n```\n",
            12,
            "reserved metadata",
        ),
        ("```ts\n// example: good\n// surprise: value\n```\n", 12, "unknown metadata"),
    ],
)
def test_rejects_invalid_participating_blocks(
    tmp_path: Path, block: str, line: int, message: str
) -> None:
    path = _write(tmp_path, _document(toolchain=_toolchain(), proofs="", blocks=block))

    with pytest.raises(MarkerError) as raised:
        parse_document(path)

    assert raised.value.path == path
    assert raised.value.line == line
    assert message in raised.value.message


def test_rejects_duplicate_ids_unused_proofs_and_unterminated_fences(
    tmp_path: Path,
) -> None:
    proofs = '  case:\n    file: "tests/case.test.ts"\n    test: "works"\n'
    duplicate = (
        "```ts\n// example: bad-behavior\n// example-id: same\n// expect-proof: case\n```\n\n"
        "```tsx\n// example: bad-behavior\n// example-id: same\n// expect-proof: case\n```\n"
    )
    with pytest.raises(MarkerError, match="duplicate example-id") as duplicate_error:
        parse_document(
            _write(
                tmp_path,
                _document(toolchain=_toolchain(), proofs=proofs, blocks=duplicate),
            )
        )
    assert duplicate_error.value.line == 21

    unused = "```ts\n// example: good\nexport {};\n```\n"
    with pytest.raises(MarkerError, match="unused proof"):
        parse_document(
            _write(
                tmp_path,
                _document(toolchain=_toolchain(), proofs=proofs, blocks=unused),
            )
        )

    unterminated = "```ts\n// example: good\nexport {};\n"
    with pytest.raises(MarkerError, match="unterminated") as unterminated_error:
        parse_document(
            _write(
                tmp_path,
                _document(toolchain=_toolchain(), proofs="", blocks=unterminated),
            )
        )
    assert unterminated_error.value.line == 12


@pytest.mark.parametrize(
    ("toolchain", "expected_line"),
    [
        (_toolchain().replace('  node: "22.16.0"\n', ""), 2),
        (
            _toolchain().replace('  typescript: "6.0.3"', '  typescript: "^6.0.3"'),
            4,
        ),
        (
            _toolchain().replace(
                "  dependencies:\n", '  unknown: "1.0.0"\n  dependencies:\n'
            ),
            8,
        ),
    ],
)
def test_rejects_toolchain_schema_and_nonexact_versions(
    tmp_path: Path, toolchain: str, expected_line: int
) -> None:
    path = _write(
        tmp_path,
        _document(
            toolchain=toolchain, proofs="", blocks="```ts\n// example: good\n```\n"
        ),
    )

    with pytest.raises(MarkerError) as raised:
        parse_document(path)

    assert raised.value.path == path
    assert raised.value.line == expected_line


@pytest.mark.parametrize(
    "test_runner",
    ["3.2.4", "vitest@latest", "vitest@^4.0.0", "vitest@4.0", "@vitest@4.0.0"],
)
def test_test_runner_requires_a_named_exact_version(
    tmp_path: Path, test_runner: str
) -> None:
    path = _write(
        tmp_path,
        _document(
            toolchain=_toolchain(test_runner=test_runner),
            proofs="",
            blocks="```ts\n// example: good\n```\n",
        ),
    )

    with pytest.raises(MarkerError, match="test_runner") as raised:
        parse_document(path)

    assert raised.value.path == path
    assert raised.value.line == 7


@pytest.mark.parametrize(
    ("kind", "metadata", "message"),
    [
        ("unknown", "", "first nonblank line"),
        ("bad-gate", "// expect-diagnostic eslint:rule\n", "reserved metadata"),
        ("bad-gate", "// expect-diagnostic: \n", "reserved metadata"),
        ("bad-behavior", "// example-id broken\n", "reserved metadata"),
        ("bad-behavior", "// example-id: \n", "reserved metadata"),
        ("bad-behavior", "// expect-proof broken\n", "reserved metadata"),
        ("bad-behavior", "// expect-proof: \n", "reserved metadata"),
        ("illustrative", "// reason because\n", "reserved metadata"),
        ("good", "//reason: because\n", "reserved metadata"),
        ("good", "// reason : because\n", "reserved metadata"),
        ("illustrative", "// reason:because\n", "reserved metadata"),
        ("illustrative", "// reason: \n", "reserved metadata"),
    ],
)
def test_rejects_malformed_reserved_metadata(
    tmp_path: Path, kind: str, metadata: str, message: str
) -> None:
    marker = f"// example: {kind}\n" if kind != "unknown" else "// example: unknown\n"
    block = f"```ts\n{marker}{metadata}export {{}};\n```\n"
    path = _write(tmp_path, _document(toolchain=_toolchain(), proofs="", blocks=block))

    with pytest.raises(MarkerError) as raised:
        parse_document(path)

    assert raised.value.path == path
    assert raised.value.line == 12
    assert message in raised.value.message


@pytest.mark.parametrize(
    "marker",
    ["// example : good", "// example:", "//example: good"],
)
def test_rejects_malformed_example_marker(tmp_path: Path, marker: str) -> None:
    path = _write(
        tmp_path,
        _document(
            toolchain=_toolchain(),
            proofs="",
            blocks=f"```ts\n{marker}\nexport {{}};\n```\n",
        ),
    )

    with pytest.raises(MarkerError, match="first nonblank line") as raised:
        parse_document(path)

    assert raised.value.path == path
    assert raised.value.line == 12


def test_rejects_conflicting_toolchains_and_misnested_dependencies(
    tmp_path: Path,
) -> None:
    conflicting = (
        "---\nexample_toolchain:\n"
        f"{_toolchain()}example_toolchain:\n{_toolchain()}example_proofs:\n---\n"
    )
    with pytest.raises(MarkerError, match="conflicting example_toolchain"):
        parse_document(_write(tmp_path, conflicting))

    misnested_toolchain = (
        "  dependencies:\n"
        '  node: "22.16.0"\n'
        '    react: "19.0.0"\n'
        '  typescript: "6.0.3"\n'
        '  eslint: "10.8.1"\n'
        '  typescript_eslint: "8.67.0"\n'
        '  test_runner: "3.2.4"\n'
    )
    malformed = _document(
        toolchain=misnested_toolchain,
        proofs="",
        blocks="```ts\n// example: good\n```\n",
    )
    with pytest.raises(MarkerError, match="dependencies") as raised:
        parse_document(_write(tmp_path, malformed))
    assert raised.value.line == 5


def test_rejects_indented_preamble_and_invalid_proof_keys(tmp_path: Path) -> None:
    indented_preamble = (
        "---\n"
        '  ignored: "value"\n'
        f"example_toolchain:\n{_toolchain()}example_proofs:\n---\n"
    )
    with pytest.raises(MarkerError, match="precede") as preamble_error:
        parse_document(_write(tmp_path, indented_preamble))
    assert preamble_error.value.line == 2

    invalid_proof_key = _document(
        toolchain=_toolchain(),
        proofs='  bad/key:\n    file: "tests/case.test.ts"\n    test: "works"\n',
        blocks="```ts\n// example: good\n```\n",
    )
    with pytest.raises(MarkerError, match="proof key") as proof_error:
        parse_document(_write(tmp_path, invalid_proof_key))
    assert proof_error.value.line == 10


def test_rejects_malformed_frontmatter_and_closing_fence(tmp_path: Path) -> None:
    malformed_frontmatter = "---\nexample_toolchain:\n" + _toolchain()
    with pytest.raises(
        MarkerError, match="unterminated frontmatter"
    ) as frontmatter_error:
        parse_document(_write(tmp_path, malformed_frontmatter))
    assert frontmatter_error.value.line == 1

    malformed_fence = _document(
        toolchain=_toolchain(),
        proofs="",
        blocks="```ts\n// example: good\n```typescript\n",
    )
    with pytest.raises(MarkerError, match="malformed closing fence") as fence_error:
        parse_document(_write(tmp_path, malformed_fence))
    assert fence_error.value.line == 12
