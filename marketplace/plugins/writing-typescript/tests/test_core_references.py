from __future__ import annotations

import re
from pathlib import Path

import doc_examples
import pytest
from doc_markers import parse_document

SKILL = Path(__file__).resolve().parents[1] / "skills/writing-typescript"
REFERENCES = {
    "typescript-versions.md": ("version boundary", "TypeScript 5.5"),
    "typescript-type-system.md": (
        "unsafe assertion",
        "excess property",
        "variance",
        "narrowing",
    ),
    "typescript-behavior.md": ("runtime defect", "gate coverage"),
    "typescript-async.md": (
        "promise ownership",
        "async-to-void",
        "cancellation",
    ),
    "typescript-collections.md": (
        "iterator consumption",
        "equality",
        "complexity",
    ),
}
DEFECT_REFERENCES = set(REFERENCES) - {"typescript-versions.md"}
ILLUSTRATIVE_MINIMUM = {
    "typescript-type-system.md": 2,
    "typescript-async.md": 1,
    "typescript-collections.md": 1,
}
OFFICIAL_SOURCES = (
    "https://www.typescriptlang.org/",
    "https://typescript-eslint.io/",
    "https://tc39.es/",
    "https://developer.mozilla.org/",
    "https://nodejs.org/",
)
TOOLCHAIN = {
    "node": "26.14.0",
    "typescript": "6.0.3",
    "eslint": "10.16.0",
    "typescript_eslint": "8.74.0",
    "test_runner": "vitest@5.1.2",
}


@pytest.mark.parametrize(("name", "topics"), REFERENCES.items())
def test_core_reference_contract(name: str, topics: tuple[str, ...]) -> None:
    path = SKILL / name
    assert path.is_file(), f"missing reference: {path}"
    text = path.read_text(encoding="utf-8")
    examples = parse_document(path)

    assert examples, f"{name} needs at least one marked TypeScript example"
    assert dict(examples[0].toolchain.dependencies) == {
        "@testing-library/react": "16.3.3"
    }
    for key, value in TOOLCHAIN.items():
        assert getattr(examples[0].toolchain, key) == value
    assert all(example.toolchain == examples[0].toolchain for example in examples)

    opening = re.split(r"^## ", text, maxsplit=1, flags=re.MULTILINE)[0]
    opening = opening.split("---", maxsplit=2)[-1]
    assert opening.count("?") == 1, f"{name} opening must ask exactly one question"
    assert any(source in text for source in OFFICIAL_SOURCES)
    for topic in topics:
        assert topic.casefold() in text.casefold(), f"{name} omits {topic}"

    for phrase in ("Preferred pattern", "Gate coverage", "Version boundary"):
        assert phrase in text
    if name in DEFECT_REFERENCES:
        bad_proofs = [example for example in examples if example.kind == "bad-behavior"]
        assert len(bad_proofs) >= 2
        assert all(example.proof is not None for example in bad_proofs)
        for index, example in enumerate(examples, start=1):
            if example.proof is None:
                continue
            proof = path.parent / "proofs" / example.proof.file
            proof_text = proof.read_text(encoding="utf-8")
            assert example.proof.test in proof_text
            assert f'../generated/example-{index}.js"' in proof_text
    if name in ILLUSTRATIVE_MINIMUM:
        illustrative = [
            example for example in examples if example.kind == "illustrative"
        ]
        assert len(illustrative) >= ILLUSTRATIVE_MINIMUM[name]
        assert all(example.reason is not None for example in illustrative)


def test_async_client_contract_executes() -> None:
    generated = doc_examples.run_document(
        SKILL / "typescript-async.md",
        Path(__file__).parent / "toolchains",
        pnpm_command=("env", "PNPM_CONFIG_DANGEROUSLY_ALLOW_ALL_BUILDS=true", "pnpm"),
        runtime_example_numbers=(6,),
    )
    assert len(generated) == 5
