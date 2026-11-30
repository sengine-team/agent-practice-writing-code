from __future__ import annotations

from pathlib import Path

import doc_examples
import pytest
from doc_examples import DocumentExampleOfflineCacheMissError
from doc_markers import parse_document

SKILL = Path(__file__).resolve().parents[1] / "skills/writing-app-state"
TOOLCHAINS = Path(__file__).parent / "toolchains"
REFERENCES = {
    "xstate-v5.md": (
        "XState v5",
        "setup",
        "actor",
        "pure guard",
        "invoked work",
        "cancellation",
        "typed parameters",
        "typegen is not supported",
        "trivial local toggle",
    ),
    "zustand.md": (
        "Zustand 5",
        "narrow selector",
        "immutable nested update",
        "one level",
        "per-request store",
        "shallow comparison",
        "local state",
        "URL state",
        "TanStack Query",
        "XState",
    ),
}


@pytest.mark.parametrize(("name", "required"), REFERENCES.items())
def test_client_state_reference_contract(name: str, required: tuple[str, ...]) -> None:
    document = SKILL / name
    assert document.is_file(), f"missing reference: {document}"
    text = document.read_text(encoding="utf-8")
    examples = parse_document(document)

    assert examples
    assert any(example.kind != "illustrative" for example in examples)
    assert all(example.toolchain == examples[0].toolchain for example in examples)
    assert all(term.casefold() in text.casefold() for term in required)
    assert "Preferred pattern" in text
    assert "Gate coverage" in text
    assert "Version boundary" in text


def test_xstate_reference_stays_on_stable_v5() -> None:
    text = (SKILL / "xstate-v5.md").read_text(encoding="utf-8")

    assert "https://stately.ai/docs/" in text
    assert "XState v6" not in text
    assert "@xstate/typegen" not in text
    assert "tsTypes" not in text
    assert "createActor" in text
    assert "fromPromise" in text
    assert "AbortSignal" in text
    assert "params" in text
    assert "exactOptionalPropertyTypes" in text
    assert "skipLibCheck" in text
    examples = parse_document(SKILL / "xstate-v5.md")
    assert examples[0].kind == "illustrative"
    assert examples[0].reason is not None
    assert "declaration incompatibility" in examples[0].reason


def test_zustand_reference_requires_evidence_before_a_new_store() -> None:
    text = (SKILL / "zustand.md").read_text(encoding="utf-8")

    assert "https://zustand.docs.pmnd.rs/" in text
    assert "An installed Zustand dependency is not evidence" in text
    assert "which consumers" in text
    assert "who writes" in text
    assert "do not force" in text.casefold()
    assert "useShallow" in text
    assert "Object.is" in text


def test_client_state_examples_pin_current_stable_packages() -> None:
    xstate = parse_document(SKILL / "xstate-v5.md")
    zustand = parse_document(SKILL / "zustand.md")

    assert dict(xstate[0].toolchain.dependencies) == {
        "@types/node": "26.2.0",
        "xstate": "5.32.5",
    }
    assert dict(zustand[0].toolchain.dependencies) == {"zustand": "5.0.15"}


def test_xstate_guard_paths_have_a_runtime_proof() -> None:
    examples = parse_document(SKILL / "xstate-v5.md")
    proofs = [
        example
        for example in examples
        if example.kind == "good"
        and "guards reject and allow the intended paths" in example.body
    ]

    assert len(proofs) == 1
    assert "rejected" in proofs[0].body
    assert "allowed" in proofs[0].body


def test_zustand_store_semantics_have_a_runtime_proof() -> None:
    examples = parse_document(SKILL / "zustand.md")
    proofs = [
        example
        for example in examples
        if example.kind == "good" and "notifications" in example.body
    ]

    assert len(proofs) == 1
    assert "replace" in proofs[0].body
    assert "notifications" in proofs[0].body


@pytest.mark.parametrize("name", REFERENCES)
def test_client_state_runtime_examples_execute(name: str) -> None:
    document = SKILL / name
    if not document.is_file():
        pytest.skip("reference contract reports the missing document")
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
            runtime_example_numbers=((3, 4) if name == "xstate-v5.md" else (1, 2, 3)),
        )
    except DocumentExampleOfflineCacheMissError as error:
        pytest.skip(str(error))

    assert len(generated) == expected
