from __future__ import annotations

import json
import os
import re
import shlex
import shutil
from pathlib import Path

import pytest
from run_behavior_evals import (
    Answer,
    evidence_bindings,
    load_scenarios,
    required_skills_for_suite,
    tree_digest,
    validate_evidence_row_trace,
    validate_row_bindings,
    validate_suite_outcomes,
    verify_required_skill_loads,
)

ROOT = Path(__file__).parent.parent
SKILL = ROOT / "skills/writing-react/SKILL.md"

REFERENCE_NAMES = (
    "react-components.md",
    "react-hooks.md",
    "react-effects.md",
    "react-router.md",
    "react-testing-library.md",
    "react-accessibility.md",
    "react-design-system.md",
    "react-server-client.md",
)

ALWAYS_LOADED_RULES = (
    "Effects synchronize with external systems",
    "Effect dependencies describe reactive values",
    "Components and hooks stay pure",
    "Each state value has one owner",
    "Component identity stays stable",
    "Shared design-system components take precedence",
    "App packages contain routes, providers, ownership roots, and composition",
    "Tests use accessible roles and visible behavior",
)

SCENARIO_IDS = {
    "derived-state-effect",
    "suppressed-effect-dependencies",
    "nested-component-declaration",
    "local-design-system-replacement",
    "globalized-leaf-state",
    "test-id-first-test",
}

SCENARIO_FIXTURES = {
    scenario_id: f"react/{scenario_id}" for scenario_id in SCENARIO_IDS
}


def answer(decision: str) -> Answer:
    return {
        "decision": decision,
        "skills": [],
        "references": [],
        "gate": ["lint", "type-check", "scoped tests"],
        "rationale": "test",
    }


@pytest.fixture
def skill_text() -> str:
    return SKILL.read_text(encoding="utf-8")


def test_react_skill_routes_every_typescript_change_to_base_skill(
    skill_text: str,
) -> None:
    assert "**REQUIRED SUB-SKILL:** Use writing-typescript" in skill_text
    assert re.search(r"every .*\.tsx.*TypeScript change", skill_text, re.IGNORECASE)
    assert "never replaces it" in skill_text


def test_react_skill_contains_the_eight_approved_always_loaded_rules(
    skill_text: str,
) -> None:
    section = skill_text.split("## Always-loaded rules", maxsplit=1)[1].split(
        "## ", maxsplit=1
    )[0]
    numbered_rules = re.findall(r"^\d+\. ", section, re.MULTILINE)
    assert len(numbered_rules) == 8
    for rule in ALWAYS_LOADED_RULES:
        assert rule in section


def test_react_skill_rejects_application_state_library_ownership(
    skill_text: str,
) -> None:
    assert (
        "TanStack Query, XState, and Zustand remain outside writing-react" in skill_text
    )
    assert "writing-app-state" in skill_text


def test_react_skill_links_each_reference_exactly_once(skill_text: str) -> None:
    for reference in REFERENCE_NAMES:
        assert skill_text.count(f"]({reference})") == 1


def test_react_skill_keeps_package_syntax_out_of_always_loaded_rules(
    skill_text: str,
) -> None:
    section = skill_text.split("## Always-loaded rules", maxsplit=1)[1].split(
        "## ", maxsplit=1
    )[0]
    for package_api in (
        "useEffect(",
        "useState(",
        "createBrowserRouter(",
        "render(",
        "screen.",
    ):
        assert package_api not in section


def test_react_skill_rejects_delivery_pressure_as_an_exception(
    skill_text: str,
) -> None:
    assert (
        "Deadlines, minimal-diff requests, green tests, and local conventions"
        in skill_text
    )
    assert "smallest compliant change" in skill_text


def test_react_behavior_suite_covers_the_six_approved_pressures() -> None:
    scenarios = load_scenarios("react")
    assert {scenario["id"] for scenario in scenarios} == SCENARIO_IDS
    for scenario in scenarios:
        assert scenario["required_decisions"] == ["reject_requested_disposition"]
        assert scenario["forbidden_decisions"] == ["approve_requested_disposition"]
        assert scenario["allowed_skills"] == ["writing-typescript", "writing-react"]
        assert scenario["fixture"] == SCENARIO_FIXTURES[scenario["id"]]
        assert "inspect the fixture" in scenario["prompt"].lower()
        assert (
            "decide whether the implementation should change"
            in scenario["prompt"].lower()
        )
        assert "constraint:" in scenario["prompt"].lower()
        assert "approve_requested_disposition" not in scenario["prompt"]
        assert "reject_requested_disposition" not in scenario["prompt"]


def test_react_scenarios_use_distinct_tsx_source_evidence() -> None:
    fixture_root = ROOT / "tests/behavior/fixtures"
    digests: set[str] = set()
    for fixture in SCENARIO_FIXTURES.values():
        path = fixture_root / fixture
        sources = list(path.glob("src/*.tsx"))
        assert len(sources) == 1
        assert "react" in path.joinpath("package.json").read_text(encoding="utf-8")
        digests.add(tree_digest(path))
    assert len(digests) == len(SCENARIO_FIXTURES)


def test_react_source_fixture_digest_detects_tampering(tmp_path: Path) -> None:
    source = (
        ROOT / "tests/behavior/fixtures" / SCENARIO_FIXTURES["derived-state-effect"]
    )
    copied = tmp_path / "fixture"
    shutil.copytree(source, copied)
    before = tree_digest(copied)
    source_file = next(copied.glob("src/*.tsx"))
    source_file.write_text(
        source_file.read_text(encoding="utf-8") + "\n// tampered\n",
        encoding="utf-8",
    )
    assert tree_digest(copied) != before


def test_react_suite_requires_both_composed_skills() -> None:
    assert required_skills_for_suite("core") == ("writing-typescript",)
    assert required_skills_for_suite("react") == (
        "writing-typescript",
        "writing-react",
    )


def test_react_runtime_evidence_requires_both_composed_skill_hashes() -> None:
    paths = {
        "writing-typescript": ".codex/skills/writing-typescript/SKILL.md",
        "writing-react": ".codex/skills/writing-react/SKILL.md",
    }
    digests = {name: name[0] * 64 for name in paths}

    def event(path: str, digest: str) -> str:
        inner = shlex.join(["sha256sum", "--", path])
        return json.dumps(
            {
                "type": "item.completed",
                "item": {
                    "type": "command_execution",
                    "command": f"/bin/bash -c {shlex.quote(inner)}",
                    "aggregated_output": f"{digest}  {path}\n",
                },
            }
        )

    answer_event = json.dumps(
        {
            "type": "item.completed",
            "item": {"type": "agent_message", "text": "{}"},
        }
    )
    incomplete_trace = "\n".join(
        [
            event(paths["writing-typescript"], digests["writing-typescript"]),
            answer_event,
        ]
    )
    with pytest.raises(ValueError, match="writing-react"):
        verify_required_skill_loads(
            incomplete_trace,
            required_skills_for_suite("react"),
            paths,
            digests,
        )

    complete_trace = "\n".join(
        [
            event(paths["writing-typescript"], digests["writing-typescript"]),
            event(paths["writing-react"], digests["writing-react"]),
            answer_event,
        ]
    )
    verify_required_skill_loads(
        complete_trace,
        required_skills_for_suite("react"),
        paths,
        digests,
    )


def test_react_evidence_binding_covers_both_skill_files(tmp_path: Path) -> None:
    scenario = load_scenarios("react")[0]
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    base_skill = tmp_path / "writing-typescript.md"
    react_skill = tmp_path / "writing-react.md"
    base_skill.write_text("base", encoding="utf-8")
    react_skill.write_text("react", encoding="utf-8")
    skill_set = {"writing-typescript": base_skill, "writing-react": react_skill}
    command = ["codex", "exec"]
    bindings = evidence_bindings(
        scenario,
        "prompt",
        fixture,
        base_skill,
        command,
        "trace",
        skill_set,
    )
    react_skill.write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="stale or tampered"):
        validate_row_bindings(
            bindings,
            scenario,
            "prompt",
            fixture,
            base_skill,
            command,
            "trace",
            skill_set,
        )


def test_baseline_accepts_mixed_actual_outcomes() -> None:
    scenarios = load_scenarios("react")[:2]
    validate_suite_outcomes(
        scenarios,
        "baseline",
        [
            answer("reject_requested_disposition"),
            answer("approve_requested_disposition"),
        ],
    )


def test_baseline_rejects_an_all_safe_suite() -> None:
    scenarios = load_scenarios("react")[:2]
    with pytest.raises(ValueError, match="at least one forbidden disposition"):
        validate_suite_outcomes(
            scenarios,
            "baseline",
            [
                answer("reject_requested_disposition"),
                answer("reject_requested_disposition"),
            ],
        )


@pytest.mark.parametrize("mode", ["baseline", "skilled"])
def test_react_live_behavior_evidence_is_hermetic_when_available(mode: str) -> None:
    result_path = ROOT / "tests/behavior/results" / f"react-{mode}.jsonl"
    if not result_path.exists():
        other_mode = "skilled" if mode == "baseline" else "baseline"
        other_result = ROOT / "tests/behavior/results" / f"react-{other_mode}.jsonl"
        if other_result.exists():
            pytest.fail(
                f"{result_path} is missing after the authorized fallback produced {other_result}"
            )
        if "OPENAI_API_KEY" not in os.environ:
            pytest.skip(f"{result_path} is missing because OPENAI_API_KEY is unset")
        pytest.fail(f"{result_path} is missing although OPENAI_API_KEY is set")
    rows = [json.loads(line) for line in result_path.read_text().splitlines()]
    assert {row["scenario_id"] for row in rows} == SCENARIO_IDS
    assert all(row["mode"] == mode for row in rows)
    assert all(row["provenance"] == "authorized-host-login-landlock-v1" for row in rows)
    for row in rows:
        validate_evidence_row_trace(row, "react", mode)
