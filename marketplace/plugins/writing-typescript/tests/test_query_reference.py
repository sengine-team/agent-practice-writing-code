from __future__ import annotations

from pathlib import Path

import doc_examples
import pytest
from doc_examples import DocumentExampleOfflineCacheMissError
from doc_markers import parse_document

REFERENCE = (
    Path(__file__).resolve().parents[1]
    / "skills/writing-app-state/tanstack-query-v5.md"
)
TOOLCHAINS = Path(__file__).parent / "toolchains"


def test_query_reference_covers_v5_contracts() -> None:
    text = REFERENCE.read_text(encoding="utf-8")
    required = (
        "TanStack Query v5",
        "object syntax",
        "serializable",
        "queryOptions",
        "mutationOptions",
        "targeted invalidation",
        "await queryClient.invalidateQueries",
        "setQueryData",
        "stable QueryClient",
        "one QueryClient per request",
        "duplicate cache",
        "v3/v4 positional",
        "@tanstack/query/exhaustive-deps",
        "@tanstack/query/no-rest-destructuring",
        "@tanstack/query/stable-query-client",
        "@tanstack/query/no-unstable-deps",
        "@tanstack/query/infinite-query-property-order",
        "@tanstack/query/no-void-query-fn",
        "@tanstack/query/mutation-property-order",
        "@tanstack/query/prefer-query-options",
    )

    assert all(term.casefold() in text.casefold() for term in required)
    assert "https://tanstack.com/query/v5/" in text
    assert "https://tanstack.com/query/v5/docs/eslint/eslint-plugin-query" in text
    assert "tanstack.com/query/latest" not in text


def test_query_examples_pin_current_v5_packages() -> None:
    examples = parse_document(REFERENCE)

    assert examples
    assert all(example.toolchain == examples[0].toolchain for example in examples)
    assert dict(examples[0].toolchain.dependencies) == {
        "@tanstack/eslint-plugin-query": "5.101.4",
        "@tanstack/query-core": "5.101.4",
        "@tanstack/react-query": "5.101.4",
        "@types/node": "26.2.0",
        "@types/react": "19.2.18",
        "react": "19.2.8",
    }
    assert any(example.kind != "illustrative" for example in examples)


def test_duplicate_cache_defect_has_linked_runtime_proof() -> None:
    examples = parse_document(REFERENCE)
    defects = [
        example for example in examples if example.example_id == "copied-query-cache"
    ]

    assert len(defects) == 1
    defect = defects[0]
    assert defect.kind == "bad-behavior"
    assert defect.proof is not None
    assert defect.proof.file == "copied-query-cache.test.ts"
    assert "setQueryData" in defect.body
    assert "copiedClientStore" in defect.body


def test_query_runtime_examples_execute() -> None:
    runtime_examples = (1, 2)
    try:
        generated = doc_examples.run_document(
            REFERENCE,
            TOOLCHAINS,
            pnpm_command=(
                "env",
                "PNPM_CONFIG_DANGEROUSLY_ALLOW_ALL_BUILDS=true",
                "corepack",
                "pnpm",
            ),
            runtime_example_numbers=runtime_examples,
        )
    except DocumentExampleOfflineCacheMissError as error:
        pytest.skip(str(error))

    assert len(generated) >= len(runtime_examples)
