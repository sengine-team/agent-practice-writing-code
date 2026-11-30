from __future__ import annotations

import re
import shutil
from pathlib import Path

import doc_examples
import pytest
from doc_examples import (
    DocumentExampleError,
    DocumentExampleOfflineCacheMissError,
    GeneratedModule,
)
from doc_markers import parse_document

SKILL = Path(__file__).resolve().parents[1] / "skills/writing-typescript"
REFERENCES = {
    "typescript-modules.md": (
        "nodenext",
        "bundler",
        '"type"',
        '"exports"',
        "import type",
        "ignores `tsconfig.json`",
        "does not type-check",
    ),
    "typescript-testing.md": (
        "cleanup ownership",
        "restore",
        "fake timers",
        "test isolation",
    ),
    "typescript-brownfield.md": (
        "partial-strict",
        "changed package",
        "new errors",
        "migration",
    ),
    "typescript-tooling.md": (
        "flat config",
        "projectService",
        "packageManager",
        "lockfile",
        "package boundary",
        "typed ESLint",
        "separate required checks",
    ),
}
OFFICIAL_SOURCES = {
    "typescript-modules.md": ("https://www.typescriptlang.org/", "https://nodejs.org/"),
    "typescript-testing.md": ("https://nodejs.org/",),
    "typescript-brownfield.md": ("https://www.typescriptlang.org/",),
    "typescript-tooling.md": (
        "https://eslint.org/",
        "https://typescript-eslint.io/",
        "https://docs.npmjs.com/",
    ),
}
TOOLCHAIN = {
    "node": "24.19.0",
    "typescript": "6.0.3",
    "eslint": "10.8.1",
    "typescript_eslint": "8.67.0",
    "test_runner": "vitest@3.2.4",
}
TOOLCHAINS = Path(__file__).parent / "toolchains"


def _execute_reference(document: Path) -> tuple[GeneratedModule, ...]:
    expected = sum(
        example.kind != "illustrative" for example in parse_document(document)
    )
    try:
        generated = doc_examples.run_document(
            document,
            TOOLCHAINS,
            pnpm_command=(
                "env",
                "PNPM_CONFIG_DANGEROUSLY_ALLOW_ALL_BUILDS=true",
                "corepack",
                "pnpm",
            ),
        )
    except DocumentExampleOfflineCacheMissError as error:
        pytest.skip(str(error))
    assert len(generated) == expected
    return generated


@pytest.mark.parametrize(("name", "topics"), REFERENCES.items())
def test_tooling_reference_contract(name: str, topics: tuple[str, ...]) -> None:
    path = SKILL / name
    assert path.is_file(), f"missing reference: {path}"
    text = path.read_text(encoding="utf-8")
    examples = parse_document(path)

    assert examples, f"{name} needs at least one marked TypeScript example"
    assert dict(examples[0].toolchain.dependencies) == {
        "@testing-library/react": "16.3.0"
    }
    for key, value in TOOLCHAIN.items():
        assert getattr(examples[0].toolchain, key) == value
    assert all(example.toolchain == examples[0].toolchain for example in examples)

    opening = re.split(r"^## ", text, maxsplit=1, flags=re.MULTILINE)[0]
    opening = opening.split("---", maxsplit=2)[-1]
    assert opening.count("?") == 1, f"{name} opening must ask exactly one question"
    assert "| Version |" in text
    assert "TypeScript 5.5" in text
    for source in OFFICIAL_SOURCES[name]:
        assert source in text
    for topic in topics:
        assert topic.casefold() in text.casefold(), f"{name} omits {topic}"


def test_tooling_requires_lint_and_typecheck_as_distinct_gates() -> None:
    text = (SKILL / "typescript-tooling.md").read_text(encoding="utf-8")
    assert "Typed ESLint does not replace `tsc`" in text
    assert "`tsc` does not replace typed ESLint" in text
    assert re.search(r"lint.+type-?check", text, flags=re.IGNORECASE | re.DOTALL)


@pytest.mark.parametrize("name", REFERENCES)
def test_core_tooling_references_exclude_framework_and_orm_guidance(name: str) -> None:
    text = (SKILL / name).read_text(encoding="utf-8").casefold()
    for phrase in (
        "react component",
        "vite plugin",
        "vitest configuration",
        "zod schema",
        "express middleware",
        "prisma client",
        "typeorm entity",
    ):
        assert phrase not in text, f"{name} contains out-of-scope guidance: {phrase}"


@pytest.mark.parametrize("name", REFERENCES)
def test_non_illustrative_examples_run_through_document_gate(name: str) -> None:
    _execute_reference(SKILL / name)


def test_broken_executable_example_fails_the_document_gate(tmp_path: Path) -> None:
    document = tmp_path / "typescript-modules.md"
    shutil.copyfile(SKILL / "typescript-modules.md", document)
    document.write_text(
        document.read_text(encoding="utf-8").replace(
            "export const byteSize", "export const byteSize BROKEN"
        ),
        encoding="utf-8",
    )

    with pytest.raises(DocumentExampleError, match="unexpected diagnostics"):
        _execute_reference(document)
