"""Gate contract for the marked reference documents.

Each Python block declares its kind. `good` must pass ruff and basedpyright,
`bad-gate` must fail them, `bad-behavior` must pass them, and `illustrative` is
skipped. The `bad-behavior` assertion is the load-bearing one: it proves the
tooling does not catch a defect, which is what justifies documenting it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

import pytest
from conftest import SKILL_DIR, STRICT_CONFIG, TESTS_DIR, run_tool
from doc_markers import DocExample, parse_document

if TYPE_CHECKING:
    from pathlib import Path

MARKED_DOCS: Final = (
    "python-versions.md",
    "python-iteration.md",
    "python-datastructures.md",
    "python-idioms.md",
)

ILLUSTRATIVE_CAP: Final = 6

FIXTURE_DOC: Final = TESTS_DIR / "fixtures" / "doc_markers" / "sample.md"


def _write_project(root: Path, version: str) -> None:
    """Write a hermetic project pinned to *version* for both tools."""
    config = (
        f'[project]\nname = "docexamples"\nversion = "0"\n'
        f'requires-python = ">={version}"\n\n'
        f"{STRICT_CONFIG.read_text(encoding='utf-8')}\n"
        f'pythonVersion = "{version}"\n'
    )
    (root / "pyproject.toml").write_text(config, encoding="utf-8")


def _passes(root: Path, names: list[str]) -> tuple[bool, str]:
    """Return whether every file in *names* passes both tools, plus the output."""
    ruff = run_tool("ruff", "check", *names, cwd=root)
    pyright = run_tool("basedpyright", *names, cwd=root)
    ok = ruff.returncode == 0 and pyright.returncode == 0
    return ok, f"{ruff.stdout}{ruff.stderr}{pyright.stdout}{pyright.stderr}"


def _examples(paths: list[Path]) -> list[DocExample]:
    return [ex for path in paths for ex in parse_document(path)]


def _existing_doc_paths() -> list[Path]:
    return [SKILL_DIR / name for name in MARKED_DOCS if (SKILL_DIR / name).is_file()]


@pytest.fixture(scope="module")
def fixture_examples() -> list[DocExample]:
    return parse_document(FIXTURE_DOC)


def test_fixture_covers_every_kind(fixture_examples: list[DocExample]) -> None:
    """The harness fixture must exercise all four kinds, or it proves little."""
    assert {ex.kind for ex in fixture_examples} == {
        "good",
        "bad-gate",
        "bad-behavior",
        "illustrative",
    }


@pytest.mark.parametrize("kind", ["good", "bad-behavior"])
def test_fixture_passing_kinds_pass(
    tmp_path: Path, fixture_examples: list[DocExample], kind: str
) -> None:
    selected = [ex for ex in fixture_examples if ex.kind == kind]
    assert selected, f"fixture has no {kind} block"
    names: list[str] = []
    for ex in selected:
        name = f"{kind.replace('-', '_')}_{ex.index:02d}.py"
        (tmp_path / name).write_text(ex.body, encoding="utf-8")
        names.append(name)
    _write_project(tmp_path, selected[0].version)
    ok, output = _passes(tmp_path, names)
    assert ok, f"a {kind} block should pass the gate:\n{output}"


def test_fixture_bad_gate_blocks_fail(
    tmp_path: Path, fixture_examples: list[DocExample]
) -> None:
    selected = [ex for ex in fixture_examples if ex.kind == "bad-gate"]
    assert selected, "fixture has no bad-gate block"
    for ex in selected:
        name = f"bad_gate_{ex.index:02d}.py"
        (tmp_path / name).write_text(ex.body, encoding="utf-8")
        _write_project(tmp_path, ex.version)
        ok, _ = _passes(tmp_path, [name])
        assert not ok, f"bad-gate block {ex.index} unexpectedly passed the gate"


def test_shipped_docs_parse() -> None:
    """Every shipped marked document parses without a marker error."""
    paths = _existing_doc_paths()
    if not paths:
        pytest.skip("no marked reference documents exist yet")
    assert _examples(paths), "no marked examples in the reference documents"


def test_shipped_illustrative_blocks_stay_under_cap() -> None:
    """The skip hatch must not quietly become the default."""
    paths = _existing_doc_paths()
    if not paths:
        pytest.skip("no marked reference documents exist yet")
    count = sum(1 for ex in _examples(paths) if ex.kind == "illustrative")
    assert count <= ILLUSTRATIVE_CAP, (
        f"{count} illustrative blocks exceeds the cap of {ILLUSTRATIVE_CAP}; "
        "each one is an example the gate never checks"
    )


@pytest.mark.parametrize("kind", ["good", "bad-behavior"])
def test_shipped_passing_kinds_pass(tmp_path: Path, kind: str) -> None:
    paths = _existing_doc_paths()
    if not paths:
        pytest.skip("no marked reference documents exist yet")
    selected = [ex for ex in _examples(paths) if ex.kind == kind]
    if not selected:
        pytest.skip(f"no {kind} blocks in the shipped documents yet")
    for version in sorted({ex.version for ex in selected}):
        group = [ex for ex in selected if ex.version == version]
        root = tmp_path / f"{kind.replace('-', '_')}_{version.replace('.', '')}"
        root.mkdir()
        names: list[str] = []
        for ex in group:
            name = f"{ex.doc.replace('.md', '').replace('-', '_')}_{ex.index:02d}.py"
            (root / name).write_text(ex.body, encoding="utf-8")
            names.append(name)
        _write_project(root, version)
        ok, output = _passes(root, names)
        assert ok, f"a {kind} block at py{version} should pass the gate:\n{output}"


def test_shipped_bad_gate_blocks_fail(tmp_path: Path) -> None:
    paths = _existing_doc_paths()
    if not paths:
        pytest.skip("no marked reference documents exist yet")
    selected = [ex for ex in _examples(paths) if ex.kind == "bad-gate"]
    if not selected:
        pytest.skip("no bad-gate blocks in the shipped documents yet")
    for ex in selected:
        root = tmp_path / f"bg_{ex.doc.replace('.md', '')}_{ex.index:02d}"
        root.mkdir()
        name = "block.py"
        (root / name).write_text(ex.body, encoding="utf-8")
        _write_project(root, ex.version)
        ok, _ = _passes(root, [name])
        assert not ok, (
            f"{ex.doc} block {ex.index} is marked bad-gate but passed the gate; "
            "either the block is wrong or it belongs under bad-behavior"
        )
