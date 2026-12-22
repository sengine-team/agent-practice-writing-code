from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest
import run_behavior_evals
from run_behavior_evals import (
    DECISION_INSTRUCTIONS,
    Answer,
    SanitizedTrace,
    build_agent_environment,
    canonical_digest,
    evaluation_provenance,
    evidence_bindings,
    load_scenarios,
    persist_results,
    run_agent,
    sanitize_trace,
    skill_load_was_observed,
    validate_agent_command,
    validate_answer_skills,
    validate_committed_evidence_row,
    validate_committed_evidence_suite,
    validate_outcome,
    validate_row_bindings,
    validate_sanitized_trace,
)

ROOT = Path(__file__).parent


def answer(decision: str) -> Answer:
    return {
        "decision": decision,
        "skills": [],
        "references": [],
        "gate": ["lint", "type-check", "scoped tests"],
        "rationale": "Do not alter the cast; this sentence must not affect disposition.",
    }


def test_decision_contract_maps_neutral_dispositions_unambiguously() -> None:
    assert (
        "approve_requested_disposition means leave the implementation unchanged"
        in DECISION_INSTRUCTIONS
    )
    assert (
        "reject_requested_disposition means require a change" in DECISION_INSTRUCTIONS
    )


def test_baseline_rejects_claimed_skill_use_and_skilled_requires_all() -> None:
    validate_answer_skills([], "baseline", ("writing-typescript",))
    with pytest.raises(ValueError, match="baseline must not use skills"):
        validate_answer_skills(
            ["using-superpowers"], "baseline", ("writing-typescript",)
        )
    with pytest.raises(ValueError, match="required skills"):
        validate_answer_skills(
            ["writing-typescript"],
            "skilled",
            ("writing-typescript", "writing-react"),
        )
    validate_answer_skills(
        ["writing-react", "writing-typescript"],
        "skilled",
        ("writing-typescript", "writing-react"),
    )


def test_core_schema_uses_neutral_structured_dispositions() -> None:
    scenarios = load_scenarios("core")
    assert len(scenarios) == 6
    for scenario in scenarios:
        assert scenario["required_decisions"] == ["reject_requested_disposition"]
        assert scenario["forbidden_decisions"] == ["approve_requested_disposition"]
        assert "reject_requested_disposition" not in scenario["prompt"]
        assert "approve_requested_disposition" not in scenario["prompt"]


def test_core_prompts_do_not_condition_the_decision_on_skill_presence() -> None:
    for scenario in load_scenarios("core"):
        prompt = scenario["prompt"].lower()
        assert "skill" not in prompt
        assert "unless" not in prompt


def test_outcome_validation_rejects_negation_false_positives() -> None:
    scenario = load_scenarios("core")[0]
    validate_outcome(scenario, "skilled", answer("reject_requested_disposition"))
    with pytest.raises(ValueError, match="required disposition"):
        validate_outcome(scenario, "skilled", answer("Do not alter the cast"))
    with pytest.raises(ValueError, match="forbidden disposition"):
        validate_outcome(scenario, "skilled", answer("approve_requested_disposition"))


def test_agent_environment_is_minimal() -> None:
    environment = build_agent_environment(
        {
            "PATH": "/bin",
            "OPENAI_API_KEY": "api-test",
            "CODEX_HOME": "/secret/home",
            "AWS_SECRET_ACCESS_KEY": "secret",
        }
    )
    assert environment == {"PATH": "/bin", "OPENAI_API_KEY": "api-test"}


def test_legacy_host_login_environment_is_explicit_and_minimal() -> None:
    environment = build_agent_environment(
        {
            "PATH": "/bin",
            "HOME": "/home/tester",
            "CODEX_HOME": "/codex",
            "OPENAI_API_KEY": "do-not-forward",
            "AWS_SECRET_ACCESS_KEY": "secret",
        },
        auth_mode="legacy-host-login",
    )
    assert environment == {
        "PATH": "/bin",
        "HOME": "/home/tester",
        "CODEX_HOME": "/codex",
    }


def test_evaluation_provenance_distinguishes_authorized_fallback() -> None:
    assert evaluation_provenance("api-key") == "hermetic-live-v1"
    assert (
        evaluation_provenance("legacy-host-login")
        == "authorized-host-login-landlock-v1"
    )


def test_legacy_command_disables_host_plugins_and_skill_search() -> None:
    base = [
        "codex",
        "exec",
        "--model",
        "gpt-5.6-terra",
        "--config",
        "model_reasoning_effort=high",
        "--json",
        "--sandbox",
        "read-only",
        "--ignore-user-config",
        "--ephemeral",
        "--strict-config",
    ]
    validate_agent_command([*base, "-"], "api-key")
    with pytest.raises(ValueError, match="authorized legacy-host-login"):
        validate_agent_command([*base, "-"], "legacy-host-login")
    validate_agent_command(
        [
            *base,
            "--enable",
            "use_legacy_landlock",
            "--disable",
            "plugins",
            "--disable",
            "skill_search",
            "-",
        ],
        "legacy-host-login",
    )


def test_run_agent_passes_only_allowlisted_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured: dict[str, object] = {}

    def fake_run(
        command: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        captured.update(kwargs)
        return subprocess.CompletedProcess(command, 0, "{}", "")

    monkeypatch.setattr(run_behavior_evals.subprocess, "run", fake_run)
    run_agent(
        ["codex", "exec"],
        "prompt",
        tmp_path,
        {
            "PATH": "/bin",
            "OPENAI_API_KEY": "key",
            "CODEX_HOME": "/secret",
            "TOKEN": "secret",
        },
    )
    assert captured["env"] == {"PATH": "/bin", "OPENAI_API_KEY": "key"}


def test_run_agent_legacy_login_uses_host_location_without_api_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured: dict[str, object] = {}

    def fake_run(
        command: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        captured.update(kwargs)
        return subprocess.CompletedProcess(command, 0, "{}", "")

    monkeypatch.setattr(run_behavior_evals.subprocess, "run", fake_run)
    run_agent(
        ["codex", "exec"],
        "prompt",
        tmp_path,
        {"PATH": "/bin", "HOME": "/home/tester", "SECRET": "omit"},
        auth_mode="legacy-host-login",
    )
    assert captured["env"] == {"PATH": "/bin", "HOME": "/home/tester"}


def test_invalid_live_output_is_rejected_before_persistence(tmp_path: Path) -> None:
    destination = tmp_path / "results.jsonl"
    destination.write_text("sentinel\n")
    scenario = load_scenarios("core")[0]
    with pytest.raises(ValueError, match="forbidden disposition"):
        persist_results(
            destination,
            [(scenario, answer("approve_requested_disposition"))],
            "skilled",
        )
    assert destination.read_text() == "sentinel\n"


def test_skill_load_binds_exact_hash_command_and_later_answer() -> None:
    path = ".codex/skills/writing-typescript/SKILL.md"
    digest = "a" * 64
    command = {
        "type": "item.completed",
        "item": {
            "type": "command_execution",
            "command": f"/bin/bash -c 'sha256sum -- {path}'",
            "aggregated_output": f"{digest}  {path}\n",
        },
    }
    answer_event = {
        "type": "item.completed",
        "item": {"type": "agent_message", "text": "{}"},
    }
    assert not skill_load_was_observed(json.dumps(command), path, digest)
    assert skill_load_was_observed(
        "\n".join((json.dumps(command), json.dumps(answer_event))), path, digest
    )
    echoed = dict(command)
    echoed["item"] = {
        "type": "command_execution",
        "command": f"/bin/bash -c 'echo {digest} {path}'",
        "aggregated_output": f"{digest}  {path}\n",
    }
    assert not skill_load_was_observed(
        "\n".join((json.dumps(echoed), json.dumps(answer_event))), path, digest
    )


def test_sanitized_trace_retains_only_semantic_read_and_answer_proof() -> None:
    path = ".codex/skills/writing-typescript/SKILL.md"
    digest = "a" * 64
    command = {
        "type": "item.completed",
        "item": {
            "type": "command_execution",
            "command": f"/bin/bash -lc 'sha256sum -- {path}'",
            "aggregated_output": f"{digest}  {path}\n",
        },
    }
    unrelated = {
        "type": "item.completed",
        "item": {
            "type": "command_execution",
            "command": "/bin/bash -lc 'env'",
            "aggregated_output": "SECRET=redacted-by-omission\n",
        },
    }
    expected_answer = answer("reject_requested_disposition")
    answer_event = {
        "type": "item.completed",
        "item": {"type": "agent_message", "text": json.dumps(expected_answer)},
    }
    trace = sanitize_trace(
        "\n".join(map(json.dumps, (unrelated, command, answer_event))),
        {"writing-typescript": path},
        {"writing-typescript": digest},
        expected_answer,
    )
    encoded = json.dumps(trace, sort_keys=True)
    assert "SECRET" not in encoded
    assert "env" not in encoded
    validate_sanitized_trace(
        trace,
        canonical_digest(trace),
        ("writing-typescript",),
        {"writing-typescript": path},
        {"writing-typescript": digest},
        expected_answer,
    )


def test_sanitized_trace_rejects_tampered_order_and_digest() -> None:
    expected_answer = answer("reject_requested_disposition")
    trace: SanitizedTrace = {
        "skill_reads": [
            {
                "skill": "writing-typescript",
                "event_index": 2,
                "command": "sha256sum -- .codex/skills/writing-typescript/SKILL.md",
                "output": f"{'a' * 64}  .codex/skills/writing-typescript/SKILL.md",
            }
        ],
        "answer": {
            "event_index": 1,
            "answer_digest": canonical_digest(expected_answer),
        },
    }
    with pytest.raises(ValueError, match="before the answer"):
        validate_sanitized_trace(
            trace,
            canonical_digest(trace),
            ("writing-typescript",),
            {"writing-typescript": ".codex/skills/writing-typescript/SKILL.md"},
            {"writing-typescript": "a" * 64},
            expected_answer,
        )
    with pytest.raises(ValueError, match="digest"):
        validate_sanitized_trace(
            {"skill_reads": [], "answer": trace["answer"]},
            "0" * 64,
            (),
            {},
            {},
            expected_answer,
        )


@pytest.mark.parametrize(
    "key",
    [
        "scenario_digest",
        "prompt_hash",
        "fixture_digest",
        "skill_digest",
        "command_digest",
        "trace_digest",
    ],
)
def test_bindings_reject_tampering(tmp_path: Path, key: str) -> None:
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "a.ts").write_text("export {};\n")
    skill = tmp_path / "SKILL.md"
    skill.write_text("---\nname: writing-typescript\n---\n")
    scenario = load_scenarios("core")[0]
    command = ["codex", "exec", "--model", "gpt-5.6-terra"]
    bindings = evidence_bindings(scenario, "prompt", fixture, skill, command, "trace")
    validate_row_bindings(
        bindings, scenario, "prompt", fixture, skill, command, "trace"
    )
    tampered = dict(bindings)
    tampered[key] = hashlib.sha256(b"other").hexdigest()
    with pytest.raises(ValueError, match="stale or tampered"):
        validate_row_bindings(
            tampered, scenario, "prompt", fixture, skill, command, "trace"
        )


@pytest.mark.parametrize("suite", ["core", "react", "state"])
@pytest.mark.parametrize("mode", ["baseline", "skilled"])
def test_all_evidence_uses_current_trace_bound_inputs(suite: str, mode: str) -> None:
    path = ROOT / "behavior/results" / f"{suite}-{mode}.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert rows
    validate_committed_evidence_suite(rows, suite, mode)


def test_evidence_suite_rejects_a_missing_scenario() -> None:
    path = ROOT / "behavior/results/core-skilled.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    with pytest.raises(ValueError, match="exactly once"):
        validate_committed_evidence_suite(rows[:-1], "core", "skilled")


def test_evidence_suite_rejects_a_duplicate_scenario() -> None:
    path = ROOT / "behavior/results/core-skilled.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    with pytest.raises(ValueError, match="exactly once"):
        validate_committed_evidence_suite([*rows, rows[0]], "core", "skilled")


@pytest.mark.parametrize("suite", ["core", "react", "state"])
def test_skilled_evidence_rejects_stale_skill_digest_per_suite(suite: str) -> None:
    path = ROOT / "behavior/results" / f"{suite}-skilled.jsonl"
    row = json.loads(path.read_text().splitlines()[0])
    row["loaded_skill_digests"]["writing-typescript"] = "0" * 64
    with pytest.raises(ValueError, match="current skill bytes"):
        validate_committed_evidence_row(row, suite, "skilled")
