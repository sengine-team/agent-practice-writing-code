from __future__ import annotations

from pathlib import Path

import doc_examples
import pytest
from doc_examples import DocumentExampleOfflineCacheMissError
from doc_markers import parse_document

SKILL = Path(__file__).resolve().parents[1] / "skills/writing-app-state"
TOOLCHAINS = Path(__file__).parent / "toolchains"
REFERENCES = {
    "router-state.md": (
        "URL ownership",
        "navigation state",
        "fetcher state",
        "loader",
        "action",
        "revalidation",
        "stale response",
    ),
    "cross-tier-state.md": (
        "backend authority",
        "job",
        "progress",
        "idempotency key",
        "retry",
        "cancellation",
        "stale",
    ),
    "state-testing.md": (
        "race",
        "cancellation",
        "cache",
        "optimistic rollback",
        "machine path",
        "ownership assertion",
        "cross-tier contract",
    ),
}


@pytest.mark.parametrize(("name", "required"), REFERENCES.items())
def test_state_integration_reference_contract(
    name: str, required: tuple[str, ...]
) -> None:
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


def test_router_reference_separates_navigation_and_fetcher_scope() -> None:
    text = (SKILL / "router-state.md").read_text(encoding="utf-8")

    assert "useNavigation" in text
    assert "useFetcher" in text
    assert "URLSearchParams" in text
    assert "Declarative mode" in text
    assert "Data or Framework mode" in text
    assert "global pending" in text
    assert "local pending" in text
    assert "https://reactrouter.com/" in text
    examples = parse_document(SKILL / "router-state.md")
    assert "this.#controller?.abort()" in examples[0].body
    assert "signal.aborted" in examples[0].body


def test_cross_tier_reference_keeps_server_implementation_out_of_scope() -> None:
    text = (SKILL / "cross-tier-state.md").read_text(encoding="utf-8")

    assert "writing-python" in text
    assert "future writing-node" in text
    assert "shared contract" in text
    assert "frontend observation" in text
    assert "HTTP method semantics alone" in text
    assert "https://www.rfc-editor.org/rfc/rfc9110" in text
    assert "FastAPI" not in text
    assert "Express" not in text


def test_state_testing_reference_requires_observable_invariants() -> None:
    text = (SKILL / "state-testing.md").read_text(encoding="utf-8")

    for invariant in (
        "late response cannot overwrite",
        "aborted work cannot commit",
        "previous cache value is restored",
        "every permitted machine path",
        "one authoritative owner",
        "same idempotency key",
    ):
        assert invariant in text.casefold()
    assert "https://tanstack.com/query/" in text
    assert "https://developer.mozilla.org/" in text


def test_app_state_routes_each_integration_reference_once() -> None:
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")

    for name in REFERENCES:
        assert text.count(f"[{name}]({name})") == 1
    assert "Router loader/revalidation or TanStack Query cache" in text


def test_app_state_routes_classified_query_state_exactly_once() -> None:
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    link = "[tanstack-query-v5.md](tanstack-query-v5.md)"

    assert text.count(link) == 1
    assert (
        "If classification identifies server data owned through TanStack Query, load "
        + link
    ) in text


def test_state_integration_examples_pin_minimal_toolchain() -> None:
    expected: dict[str, str] = {}
    for name in REFERENCES:
        examples = parse_document(SKILL / name)
        assert dict(examples[0].toolchain.dependencies) == expected
        assert examples[0].toolchain.typescript == "6.0.3"
        assert examples[0].toolchain.test_runner == "vitest@4.1.11"


def test_each_document_names_only_its_executable_proof_coverage() -> None:
    expected_claims = {
        "router-state.md": (
            "Document proof: the executable example proves that superseding work aborts its signal and that its stale result cannot commit.",
            ("this.#controller?.abort()", "request === this.#request"),
        ),
        "cross-tier-state.md": (
            "Document proof: the executable example proves that a retry with the same idempotency key returns the original accepted job.",
            ("this.#accepted.get(key)", "expect(retry).toBe(first)"),
        ),
        "state-testing.md": (
            "Document proof: the executable example proves optimistic cache write and rollback to the previous value after rejection.",
            ("cache.set(next.id, next)", 'expect(cache.get("p1")?.name).toBe("Old")'),
        ),
    }

    for name, (claim, proof_fragments) in expected_claims.items():
        text = (SKILL / name).read_text(encoding="utf-8")
        assert claim in text
        examples = parse_document(SKILL / name)
        executable = "\n".join(
            example.body for example in examples if example.kind != "illustrative"
        )
        assert all(fragment in executable for fragment in proof_fragments)
        assert "Application tests must" in text


@pytest.mark.parametrize("name", REFERENCES)
def test_state_integration_examples_execute(name: str) -> None:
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
            pnpm_command=("corepack", "pnpm"),
        )
    except DocumentExampleOfflineCacheMissError as error:
        pytest.skip(str(error))

    assert len(generated) == expected
