from __future__ import annotations

import re
from pathlib import Path

import doc_examples
import pytest
from doc_examples import DocumentExampleOfflineCacheMissError
from doc_markers import parse_document

SKILL = Path(__file__).resolve().parents[1] / "skills/writing-typescript"
TOOLCHAINS = Path(__file__).parent / "toolchains"
REFERENCES = {
    "zod-v4.md": (
        "Zod 4",
        "4.4.3",
        ".parse(",
        ".parseAsync(",
        "z.input",
        "z.output",
        "parsed output",
    ),
    "vitest.md": (
        "Vitest 4",
        "4.1.11",
        "vi.hoisted",
        "vi.resetAllMocks",
        "vi.restoreAllMocks",
        "vi.useFakeTimers",
        "vi.useRealTimers",
        "afterEach",
    ),
    "vite.md": (
        "Vite 8",
        "8.2.2",
        "tsc --noEmit",
        "isolatedModules",
        "string",
        "runtime",
        "client",
        "server",
    ),
}
OFFICIAL_DOMAINS = {
    "zod-v4.md": ("https://zod.dev/", "https://github.com/colinhacks/zod/"),
    "vitest.md": ("https://vitest.dev/", "https://github.com/vitest-dev/vitest/"),
    "vite.md": ("https://vite.dev/", "https://github.com/vitejs/vite/"),
}


@pytest.mark.parametrize(("name", "required"), REFERENCES.items())
def test_library_reference_contract(name: str, required: tuple[str, ...]) -> None:
    path = SKILL / name
    assert path.is_file(), f"missing reference: {path}"
    text = path.read_text(encoding="utf-8")
    examples = parse_document(path)

    assert examples, f"{name} needs at least one marked TypeScript example"
    assert any(example.kind != "illustrative" for example in examples)
    assert all(example.toolchain == examples[0].toolchain for example in examples)
    assert "TypeScript 5.5+" in text
    assert all(term.casefold() in text.casefold() for term in required)
    assert any(domain in text for domain in OFFICIAL_DOMAINS[name])

    opening = re.split(r"^## ", text, maxsplit=1, flags=re.MULTILINE)[0]
    opening = opening.split("---", maxsplit=2)[-1]
    assert opening.count("?") == 1
    for phrase in ("Preferred pattern", "Gate coverage", "Version boundary"):
        assert phrase in text


def test_zod_examples_pin_and_import_zod_4() -> None:
    examples = parse_document(SKILL / "zod-v4.md")
    assert dict(examples[0].toolchain.dependencies) == {"zod": "4.4.3"}
    assert any('from "zod"' in example.body for example in examples)


def test_vitest_examples_pin_the_detected_stable_major() -> None:
    examples = parse_document(SKILL / "vitest.md")
    assert examples[0].toolchain.test_runner == "vitest@4.1.11"
    assert any('from "vitest"' in example.body for example in examples)


def test_vite_examples_pin_vite_and_separate_runtime_targets() -> None:
    path = SKILL / "vite.md"
    text = path.read_text(encoding="utf-8")
    examples = parse_document(path)
    assert dict(examples[0].toolchain.dependencies) == {"vite": "8.2.2"}
    assert "import.meta.env" in text
    assert "process.env" in text


@pytest.mark.parametrize(
    ("name", "example_numbers"),
    [("zod-v4.md", (1, 2)), ("vitest.md", (2,)), ("vite.md", (2,))],
)
def test_library_runtime_examples_execute(
    name: str, example_numbers: tuple[int, ...]
) -> None:
    try:
        generated = doc_examples.run_document(
            SKILL / name,
            TOOLCHAINS,
            pnpm_command=(
                "env",
                "PNPM_CONFIG_DANGEROUSLY_ALLOW_ALL_BUILDS=true",
                "corepack",
                "pnpm",
            ),
            runtime_example_numbers=example_numbers,
        )
    except DocumentExampleOfflineCacheMissError as error:
        pytest.skip(str(error))
    assert generated


@pytest.mark.parametrize("name", REFERENCES)
def test_nonillustrative_library_examples_execute(name: str) -> None:
    document = SKILL / name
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
