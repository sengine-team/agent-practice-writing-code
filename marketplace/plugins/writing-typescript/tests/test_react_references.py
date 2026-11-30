from __future__ import annotations

import re
from pathlib import Path

import doc_examples
import pytest
from doc_examples import DocumentExampleOfflineCacheMissError
from doc_markers import parse_document

SKILL = Path(__file__).resolve().parents[1] / "skills/writing-react"
TOOLCHAINS = Path(__file__).parent / "toolchains"
REFERENCES = {
    "react-components.md": (
        "React 19",
        "purity",
        "stable identity",
        "key",
        "closest common parent",
        "error boundary",
    ),
    "react-hooks.md": (
        "React 19",
        "Rules of Hooks",
        "custom Hook",
        "stable identity",
        "dependency",
    ),
    "react-effects.md": (
        "React 19",
        "external system",
        "symmetric cleanup",
        "dependency",
        "restructure",
    ),
    "react-design-system.md": (
        "React 19",
        "design system",
        "prefer",
        "extension point",
        "composition root",
    ),
    "react-server-client.md": (
        "React 19",
        "Suspense",
        "hydration",
        "server",
        "client",
        "environment",
    ),
    "react-router.md": (
        "Declarative",
        "Data",
        "Framework",
        "loader",
        "action",
        "pending UI",
        "generated route types",
        "URL state",
    ),
    "react-testing-library.md": (
        "query priority",
        "getByRole",
        "userEvent.setup",
        "await",
        "findBy",
        "fake timers",
        "advanceTimers",
    ),
    "react-accessibility.md": (
        "keyboard",
        "focus ownership",
        "semantic",
        "accessible name",
        "visible focus",
        "focus order",
    ),
}
REACT_DEPENDENCIES = {
    "@testing-library/react": "16.3.0",
    "@types/node": "26.2.0",
    "@types/react": "19.2.18",
    "@types/react-dom": "19.2.4",
    "jsdom": "30.0.1",
    "react": "19.2.8",
    "react-dom": "19.2.8",
}
INTERACTION_DEPENDENCIES = {
    **REACT_DEPENDENCIES,
    "@testing-library/user-event": "14.6.5",
    "react-router": "8.3.0",
}
INTERACTION_REFERENCES = frozenset(
    {"react-router.md", "react-testing-library.md", "react-accessibility.md"}
)


@pytest.mark.parametrize(("name", "required"), REFERENCES.items())
def test_react_reference_contract(name: str, required: tuple[str, ...]) -> None:
    path = SKILL / name
    assert path.is_file(), f"missing reference: {path}"
    text = path.read_text(encoding="utf-8")
    examples = parse_document(path)

    assert examples, f"{name} needs a marked TypeScript example"
    assert any(example.kind != "illustrative" for example in examples)
    assert all(example.toolchain == examples[0].toolchain for example in examples)
    assert "https://react.dev/" in text
    assert all(term.casefold() in text.casefold() for term in required)

    opening = re.split(r"^## ", text, maxsplit=1, flags=re.MULTILINE)[0]
    opening = opening.split("---", maxsplit=2)[-1]
    assert opening.count("?") == 1
    for phrase in ("Preferred pattern", "Gate coverage", "Version boundary"):
        assert phrase in text

    for example in examples:
        if example.kind == "bad-behavior":
            assert example.proof is not None


def test_every_effect_example_explains_why_the_effect_is_needed() -> None:
    document = SKILL / "react-effects.md"
    if not document.is_file():
        pytest.skip("reference contract reports the missing document")
    examples = parse_document(document)
    for example in examples:
        if "useEffect" in example.body:
            assert "// Effect needed:" in example.body


def test_component_keys_distinguish_stable_derivation_from_unstable_creation() -> None:
    text = (SKILL / "react-components.md").read_text(encoding="utf-8")
    assert "Use stable domain identifiers" in text
    assert "derived during render from stable item data are also allowed" in text
    assert "random or otherwise unstable keys during render" in text


def test_router_reference_detects_mode_before_recommending_mode_apis() -> None:
    text = (SKILL / "react-router.md").read_text(encoding="utf-8")
    table = re.search(
        r"\| Mode \| Detection signal \| Available route APIs \|.*?\n\n",
        text,
        flags=re.DOTALL,
    )
    assert table is not None
    assert all(mode in table.group(0) for mode in ("Declarative", "Data", "Framework"))
    assert "Do not recommend loaders, actions, or generated route types until" in text
    assert "Data or Framework mode" in text
    assert "Framework mode" in text
    assert "generated route types" in text
    assert "writing-app-state" in text
    assert "router.state" not in text
    assert "await user.click" in text


def test_testing_reference_covers_interaction_and_time_boundaries() -> None:
    text = (SKILL / "react-testing-library.md").read_text(encoding="utf-8")
    for interaction in (
        "click",
        "type",
        "keyboard",
        "tab",
        "upload",
        "selectOptions",
    ):
        assert interaction in text
    assert "await user." in text
    assert "vi.runOnlyPendingTimers" in text
    assert "vi.useRealTimers" in text
    assert "vi.useFakeTimers" in text
    assert text.index("vi.useFakeTimers") < text.index(
        "userEvent.setup({ advanceTimers"
    )
    assert 'document.querySelector("button")!' not in text


def test_accessibility_reference_defines_keyboard_and_focus_contracts() -> None:
    text = (SKILL / "react-accessibility.md").read_text(encoding="utf-8")
    for key in (
        "native HTML",
        "Tab",
        "Enter",
        "Space",
        "Escape",
        "arrow keys",
        "focus returns",
        "programmatic focus",
        "WCAG 2.2",
    ):
        assert key in text


@pytest.mark.parametrize("name", REFERENCES)
def test_react_examples_pin_runtime_and_assert_react_behavior(name: str) -> None:
    examples = parse_document(SKILL / name)
    expected = (
        INTERACTION_DEPENDENCIES
        if name in INTERACTION_REFERENCES
        else REACT_DEPENDENCIES
    )
    assert dict(examples[0].toolchain.dependencies) == expected
    runtime = examples[0].body
    assert 'from "react"' in runtime or 'from "react-dom/' in runtime
    assert 'from "vitest"' in runtime
    assert "test(" in runtime


@pytest.mark.parametrize("name", REFERENCES)
def test_nonillustrative_react_examples_execute(name: str) -> None:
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
            runtime_example_numbers=(1,),
        )
    except DocumentExampleOfflineCacheMissError as error:
        pytest.skip(str(error))
    assert len(generated) == expected
