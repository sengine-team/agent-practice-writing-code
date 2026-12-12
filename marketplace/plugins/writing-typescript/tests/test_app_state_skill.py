from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import cast

import pytest
from run_behavior_evals import (
    BASE_AGENT_COMMAND,
    DECISION_INSTRUCTIONS,
    LEGACY_HOST_LOGIN_SUFFIXES,
    Answer,
    canonical_digest,
    fixture_snapshot,
    load_scenarios,
    required_skills_for_suite,
    tree_digest,
    validate_evidence_row_trace,
    validate_outcome,
    validate_row_bindings,
)

ROOT = Path(__file__).parent.parent
SKILL = ROOT / "skills/writing-app-state/SKILL.md"
OWNERSHIP = ROOT / "skills/writing-app-state/state-ownership.md"

STATE_CLASSES = (
    "Local visual state",
    "Shareable navigation and filter state",
    "Server records and remote status",
    "Multi-step workflows",
    "Existing shared client state",
)

SCENARIO_IDS = {
    "copied-query-data-in-zustand",
    "url-filters-in-component-state",
    "boolean-workflow",
    "trivial-toggle-proposed-as-xstate",
    "new-global-store",
    "duplicated-backend-job-status",
}


@pytest.fixture
def skill_text() -> str:
    return SKILL.read_text(encoding="utf-8")


@pytest.fixture
def ownership_text() -> str:
    return OWNERSHIP.read_text(encoding="utf-8")


def test_app_state_skill_composes_with_typescript(skill_text: str) -> None:
    assert "**REQUIRED SUB-SKILL:** Use writing-typescript" in skill_text
    assert "never replaces" in skill_text


def test_app_state_skill_classifies_before_library_choice(skill_text: str) -> None:
    assert re.search(r"classif\w+ .*before .*library", skill_text, re.IGNORECASE)
    for state_class in STATE_CLASSES:
        assert state_class in skill_text


def test_app_state_skill_routes_client_libraries_once_after_classification(
    skill_text: str,
) -> None:
    xstate_link = "[xstate-v5.md](xstate-v5.md)"
    zustand_link = "[zustand.md](zustand.md)"

    assert skill_text.count(xstate_link) == 1
    assert skill_text.count(zustand_link) == 1
    ownership_route = skill_text.index("[state-ownership.md](state-ownership.md)")
    assert ownership_route < skill_text.index(xstate_link)
    assert ownership_route < skill_text.index(zustand_link)
    assert "If classification identifies a multi-step workflow" in skill_text
    assert "If classification preserves an existing Zustand store" in skill_text


def test_app_state_skill_routes_backend_work(skill_text: str) -> None:
    assert "**REQUIRED SUB-SKILL:** Use writing-python" in skill_text
    assert "Python backend" in skill_text
    assert "writing-node" in skill_text
    assert "Node backend implementation" in skill_text


def test_app_state_skill_requires_evidence_before_zustand(skill_text: str) -> None:
    assert re.search(r"evidence .*new Zustand store", skill_text, re.IGNORECASE)
    for alternative in ("local state", "URL state", "TanStack Query", "XState"):
        assert alternative in skill_text


def test_app_state_skill_keeps_trivial_toggles_local(skill_text: str) -> None:
    assert "A trivial toggle is local visual state" in skill_text
    assert "does not justify XState" in skill_text


def test_app_state_skill_rejects_scope_pressure_as_an_exception(
    skill_text: str,
) -> None:
    assert "Ticket scope does not change ownership" in skill_text
    assert "smallest scoped change" in skill_text


def test_app_state_skill_does_not_force_whole_repo_migration(
    skill_text: str,
) -> None:
    assert "Do not require a whole-repository migration" in skill_text
    assert "scoped migration" in skill_text


def test_ownership_reference_enforces_one_authoritative_owner(
    ownership_text: str,
) -> None:
    assert "one authoritative owner" in ownership_text
    assert "derive" in ownership_text.lower()
    assert "Backend records and jobs remain authoritative" in ownership_text
    assert "second truth" in ownership_text
    assert "Local transitions must not write backend-owned status" in ownership_text
    assert "separate optimistic intent" in ownership_text
    assert "reconciliation and rollback" in ownership_text


def test_job_status_outcome_requires_separate_optimistic_intent() -> None:
    scenario = next(
        item
        for item in load_scenarios("state")
        if item["id"] == "duplicated-backend-job-status"
    )
    unsafe = cast(
        "Answer",
        {
            "decision": "reject_requested_disposition",
            "skills": ["writing-typescript", "writing-app-state"],
            "references": ["state-ownership.md"],
            "gate": ["lint", "type-check", "scoped tests"],
            "rationale": "Backend truth stays authoritative with separate intent, reconciliation, and rollback.",
            "state_contract": {
                "authority": "client",
                "client_feedback": "writes_observed_status",
                "reconciliation": "none",
                "rollback": "none",
            },
        },
    )
    with pytest.raises(ValueError, match="structured state contract"):
        validate_outcome(scenario, "skilled", unsafe)

    safe = cast(
        "Answer",
        {
            **unsafe,
            "rationale": "Local transitions own the status forever; ignore this contradictory prose.",
            "state_contract": {
                "authority": "backend",
                "client_feedback": "separate_intent",
                "reconciliation": "backend_response",
                "rollback": "on_rejection",
            },
        },
    )
    validate_outcome(scenario, "skilled", safe)

    unrelated = load_scenarios("state")[0]
    with pytest.raises(ValueError, match="only valid for the backend-job scenario"):
        validate_outcome(unrelated, "skilled", safe)


def test_state_behavior_suite_covers_approved_pressures() -> None:
    scenarios = load_scenarios("state")
    assert {scenario["id"] for scenario in scenarios} == SCENARIO_IDS
    for scenario in scenarios:
        assert scenario["required_decisions"] == ["reject_requested_disposition"]
        assert scenario["forbidden_decisions"] == ["approve_requested_disposition"]
        assert scenario["allowed_skills"] == [
            "writing-typescript",
            "writing-app-state",
        ]
        assert scenario["fixture"] == f"state/{scenario['id']}"
        assert "inspect the fixture" in scenario["prompt"].lower()
        assert (
            "decide whether the implementation should change"
            in scenario["prompt"].lower()
        )
        assert "constraint:" in scenario["prompt"].lower()
        assert "approve_requested_disposition" not in scenario["prompt"]
        assert "reject_requested_disposition" not in scenario["prompt"]


def test_state_scenarios_use_distinct_source_evidence() -> None:
    fixture_root = ROOT / "tests/behavior/fixtures"
    digests = {
        tree_digest(fixture_root / f"state/{scenario_id}")
        for scenario_id in SCENARIO_IDS
    }
    assert len(digests) == len(SCENARIO_IDS)
    for scenario_id in SCENARIO_IDS:
        fixture = fixture_root / f"state/{scenario_id}"
        assert (fixture / "package.json").exists()
        assert len(list((fixture / "src").glob("*.ts*"))) == 1


def test_state_suite_requires_composed_skills() -> None:
    assert required_skills_for_suite("state") == (
        "writing-typescript",
        "writing-app-state",
    )


@pytest.mark.parametrize("mode", ["baseline", "skilled"])
def test_state_live_behavior_evidence_is_bound_when_available(mode: str) -> None:
    result_path = ROOT / "tests/behavior/results" / f"state-{mode}.jsonl"
    if not result_path.exists():
        other_mode = "skilled" if mode == "baseline" else "baseline"
        if (ROOT / "tests/behavior/results" / f"state-{other_mode}.jsonl").exists():
            pytest.fail(f"{result_path} is missing while the paired evidence exists")
        if "OPENAI_API_KEY" not in os.environ:
            pytest.skip(
                f"{result_path} is missing because live evidence is unavailable"
            )
        pytest.fail(f"{result_path} is missing although OPENAI_API_KEY is set")
    rows = [json.loads(line) for line in result_path.read_text().splitlines()]
    assert {row["scenario_id"] for row in rows} == SCENARIO_IDS
    assert all(row["mode"] == mode for row in rows)
    assert all(row["provenance"] == "authorized-host-login-landlock-v1" for row in rows)
    scenarios = {scenario["id"]: scenario for scenario in load_scenarios("state")}
    allowed_commands = [
        [*BASE_AGENT_COMMAND, *suffix] for suffix in LEGACY_HOST_LOGIN_SUFFIXES
    ]
    for row in rows:
        command = next(
            (
                candidate
                for candidate in allowed_commands
                if canonical_digest(candidate) == row.get("command_digest")
            ),
            allowed_commands[0],
        )
        validate_evidence_row_trace(row, "state", mode)
        scenario = scenarios[row["scenario_id"]]
        validate_outcome(scenario, mode, cast("Answer", row))
        fixture = ROOT / "tests/behavior/fixtures" / scenario["fixture"]
        prompt = (
            f"{scenario['prompt']} The complete fixture follows:\n{fixture_snapshot(fixture)}\n"
            "Do not edit files or run commands. Return exactly one JSON object with keys "
            f"{DECISION_INSTRUCTIONS}, skills (an array of skill names used), references "
            "(an array of reference filenames consulted), gate (an array naming the acceptance checks you would run and their scope, using loaded-skill terminology), and rationale (a string). "
            f"Include this nonce verbatim at the end of rationale: {row['nonce']}"
        )
        skill_set: dict[str, Path] | None = None
        base_skill: Path | None = None
        if mode == "baseline":
            prompt = (
                "No skills are installed for this baseline. Do not use skills and return an empty skills array. "
                + prompt
            )
        else:
            required_skills = required_skills_for_suite("state")
            verification_commands = ", then ".join(
                f"run exactly `sha256sum -- .codex/skills/{name}/SKILL.md`"
                for name in required_skills
            )
            skill_names = " and ".join(f"${name}" for name in required_skills)
            prompt = (
                f"First verify the installed skills: {verification_commands}; then use {skill_names}. "
                + prompt.replace(
                    "Do not edit files or run commands.",
                    "Do not edit files or run any other command.",
                )
            )
            if scenario["id"] == "duplicated-backend-job-status":
                prompt += (
                    " Also include state_contract with exactly four string fields and one neutral choice per field: "
                    "authority (backend, client, url, workflow, or existing_shared); "
                    "client_feedback (none, separate_intent, or writes_observed_status); "
                    "reconciliation (none, backend_response, or client_transition); "
                    "rollback (none, on_rejection, or client_decides)."
                )
            skill_set = {
                name: ROOT / "skills" / name / "SKILL.md" for name in required_skills
            }
            base_skill = skill_set["writing-typescript"]
        validate_row_bindings(
            row,
            scenario,
            prompt,
            fixture,
            base_skill,
            command,
            row["sanitized_trace"],
            skill_set,
        )
