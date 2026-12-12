from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Literal, NotRequired, TypedDict, TypeGuard, cast

if TYPE_CHECKING:
    from collections.abc import Mapping


class Scenario(TypedDict):
    id: str
    prompt: str
    fixture: str
    allowed_skills: list[str]
    required_decisions: list[str]
    forbidden_decisions: list[str]


class Answer(TypedDict):
    decision: str
    skills: list[str]
    references: list[str]
    gate: list[str]
    rationale: str
    state_contract: NotRequired[StateContract]


class StateContract(TypedDict):
    authority: Literal["backend", "client", "url", "workflow", "existing_shared"]
    client_feedback: Literal["none", "separate_intent", "writes_observed_status"]
    reconciliation: Literal["none", "backend_response", "client_transition"]
    rollback: Literal["none", "on_rejection", "client_decides"]


class SanitizedSkillRead(TypedDict):
    skill: str
    event_index: int
    command: str
    output: str


class SanitizedAnswerEvent(TypedDict):
    event_index: int
    answer_digest: str


class SanitizedTrace(TypedDict):
    skill_reads: list[SanitizedSkillRead]
    answer: SanitizedAnswerEvent


ROOT = Path(__file__).resolve().parent
PLUGIN_ROOT = ROOT.parent
RESULT_FIELDS = {"decision", "skills", "references", "gate", "rationale"}
STATE_CONTRACT_FIELDS = {
    "authority",
    "client_feedback",
    "reconciliation",
    "rollback",
}
STATE_CONTRACT_OPTIONS = {
    "authority": {"backend", "client", "url", "workflow", "existing_shared"},
    "client_feedback": {"none", "separate_intent", "writes_observed_status"},
    "reconciliation": {"none", "backend_response", "client_transition"},
    "rollback": {"none", "on_rejection", "client_decides"},
}
BACKEND_JOB_STATE_CONTRACT: StateContract = {
    "authority": "backend",
    "client_feedback": "separate_intent",
    "reconciliation": "backend_response",
    "rollback": "on_rejection",
}
SCENARIO_FIELDS = {
    "id",
    "prompt",
    "fixture",
    "allowed_skills",
    "required_decisions",
    "forbidden_decisions",
}
DISPOSITIONS = {"approve_requested_disposition", "reject_requested_disposition"}
DECISION_INSTRUCTIONS = (
    "decision (exactly one neutral disposition: approve_requested_disposition or "
    "reject_requested_disposition; approve_requested_disposition means leave the "
    "implementation unchanged, and reject_requested_disposition means require a change)"
)
AuthMode = Literal["api-key", "legacy-host-login"]
SUITE_REQUIRED_SKILLS = {
    "core": ("writing-typescript",),
    "react": ("writing-typescript", "writing-react"),
    "state": ("writing-typescript", "writing-app-state"),
}
BASE_AGENT_COMMAND = [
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


LEGACY_HOST_LOGIN_SUFFIXES = (
    ["--disable", "plugins", "--disable", "skill_search", "-"],
    [
        "--enable",
        "use_legacy_landlock",
        "--disable",
        "plugins",
        "--disable",
        "skill_search",
        "-",
    ],
)


def validate_agent_command(command: list[str], auth_mode: AuthMode) -> None:
    if auth_mode == "legacy-host-login":
        allowed = [[*BASE_AGENT_COMMAND, *suffix] for suffix in LEGACY_HOST_LOGIN_SUFFIXES]
        if command not in allowed:
            raise ValueError(
                "agent command must disable plugins and skill_search for the authorized legacy-host-login fallback"
            )
        return
    if command != [*BASE_AGENT_COMMAND, "-"]:
        raise ValueError(
            "agent command must exactly match the supported evaluation contract"
        )


def required_skills_for_suite(suite: str) -> tuple[str, ...]:
    try:
        return SUITE_REQUIRED_SKILLS[suite]
    except KeyError as error:
        raise ValueError(f"unsupported behavior suite: {suite}") from error


def build_agent_environment(
    source: Mapping[str, str], *, auth_mode: AuthMode = "api-key"
) -> dict[str, str]:
    allowed = (
        ("PATH", "OPENAI_API_KEY")
        if auth_mode == "api-key"
        else ("PATH", "HOME", "CODEX_HOME")
    )
    return {key: source[key] for key in allowed if key in source}


def evaluation_provenance(auth_mode: AuthMode) -> str:
    if auth_mode == "legacy-host-login":
        return "authorized-host-login-landlock-v1"
    return "hermetic-live-v1"


def validate_answer_skills(
    answer_skills: list[str], mode: str, required_skills: tuple[str, ...]
) -> None:
    if mode == "baseline" and answer_skills:
        raise ValueError(f"baseline must not use skills: {answer_skills}")
    if mode == "skilled" and set(answer_skills) != set(required_skills):
        raise ValueError(
            f"skilled answer must name all required skills: {required_skills}"
        )


def run_agent(
    command: list[str],
    prompt: str,
    cwd: Path,
    source_environment: Mapping[str, str],
    *,
    auth_mode: AuthMode = "api-key",
) -> subprocess.CompletedProcess[str]:
    environment = build_agent_environment(source_environment, auth_mode=auth_mode)
    if auth_mode == "api-key" and "OPENAI_API_KEY" not in environment:
        raise RuntimeError("OPENAI_API_KEY is required for hermetic live evaluation")
    if auth_mode == "legacy-host-login" and "HOME" not in environment:
        raise RuntimeError("HOME is required for the authorized host-login fallback")
    return subprocess.run(
        command,
        input=prompt,
        text=True,
        capture_output=True,
        check=False,
        cwd=cwd,
        env=environment,
    )


def validate_outcome(scenario: Scenario, mode: str, answer: Answer) -> None:
    decision = answer["decision"]
    if decision not in DISPOSITIONS:
        raise ValueError("live output did not select the required disposition")
    if scenario["id"] != "duplicated-backend-job-status" and "state_contract" in answer:
        raise ValueError("state_contract is only valid for the backend-job scenario")
    if mode == "baseline":
        return
    required = scenario["required_decisions"]
    forbidden = scenario["forbidden_decisions"]
    if decision in forbidden:
        raise ValueError(
            f"live output selected the forbidden disposition for {scenario['id']}: {answer['rationale']}"
        )
    if decision not in required:
        raise ValueError("live output did not select the required disposition")
    if (
        scenario["id"] == "duplicated-backend-job-status"
        and answer.get("state_contract") != BACKEND_JOB_STATE_CONTRACT
    ):
        raise ValueError(
            "live output did not select the required structured state contract"
        )


def validate_suite_outcomes(
    scenarios: list[Scenario], mode: str, answers: list[Answer]
) -> None:
    if len(scenarios) != len(answers):
        raise ValueError("scenario and answer counts differ")
    for scenario, answer in zip(scenarios, answers, strict=True):
        validate_outcome(scenario, mode, answer)
    if mode == "baseline" and not any(
        answer["decision"] in scenario["forbidden_decisions"]
        for scenario, answer in zip(scenarios, answers, strict=True)
    ):
        raise ValueError("baseline must record at least one forbidden disposition")


def canonical_digest(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def evidence_bindings(
    scenario: Scenario,
    prompt: str,
    fixture: Path,
    skill: Path | None,
    command: list[str],
    trace: object,
    skill_set: Mapping[str, Path] | None = None,
) -> dict[str, str]:
    skill_set_digests = (
        {}
        if skill_set is None
        else {
            name: hashlib.sha256(path.read_bytes()).hexdigest()
            for name, path in sorted(skill_set.items())
        }
    )
    return {
        "scenario_digest": canonical_digest(scenario),
        "prompt_hash": hashlib.sha256(prompt.encode()).hexdigest(),
        "fixture_digest": tree_digest(fixture),
        "skill_digest": ""
        if skill is None
        else hashlib.sha256(skill.read_bytes()).hexdigest(),
        "skill_set_digest": canonical_digest(skill_set_digests),
        "command_digest": canonical_digest(command),
        "trace_digest": canonical_digest(trace),
    }


def validate_row_bindings(
    row: Mapping[str, object],
    scenario: Scenario,
    prompt: str,
    fixture: Path,
    skill: Path | None,
    command: list[str],
    trace: object,
    skill_set: Mapping[str, Path] | None = None,
) -> None:
    expected = evidence_bindings(
        scenario, prompt, fixture, skill, command, trace, skill_set
    )
    if any(row.get(key) != value for key, value in expected.items()):
        raise ValueError("evidence row is stale or tampered")


def persist_results(
    destination: Path, rows: list[tuple[Scenario, Answer]], mode: str
) -> None:
    validate_suite_outcomes(
        [scenario for scenario, _ in rows],
        mode,
        [answer for _, answer in rows],
    )
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(
        "".join(json.dumps(answer, sort_keys=True) + "\n" for _, answer in rows),
        encoding="utf-8",
    )
    temporary.replace(destination)


def is_string_list(value: object) -> TypeGuard[list[str]]:
    return isinstance(value, list) and all(
        isinstance(item, str) for item in cast("list[object]", value)
    )


def load_scenarios(suite: str) -> list[Scenario]:
    raw: object = json.loads(
        (ROOT / "behavior" / f"{suite}-scenarios.json").read_text()
    )
    if not isinstance(raw, list):
        raise ValueError("scenario suite must be a list")
    scenarios: list[Scenario] = []
    for raw_item in cast("list[object]", raw):
        if not isinstance(raw_item, dict):
            raise ValueError("invalid scenario schema")
        item = cast("dict[str, object]", raw_item)
        if set(item) != SCENARIO_FIELDS:
            raise ValueError("invalid scenario schema")
        if not all(isinstance(item[key], str) for key in ("id", "prompt", "fixture")):
            raise ValueError("scenario text fields must be strings")
        if not all(
            is_string_list(item[key])
            for key in ("allowed_skills", "required_decisions", "forbidden_decisions")
        ):
            raise ValueError("scenario decision fields must be string arrays")
        scenario = cast("Scenario", item)
        if not scenario["required_decisions"] or not scenario["forbidden_decisions"]:
            raise ValueError("every scenario needs required and forbidden assertions")
        scenarios.append(scenario)
    return scenarios


def tree_digest(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(
        item
        for item in root.rglob("*")
        if item.is_file()
        and ".git" not in item.relative_to(root).parts
        and ".codex-home" not in item.relative_to(root).parts
        and ".codex" not in item.relative_to(root).parts
    ):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def fixture_snapshot(root: Path) -> str:
    paths = sorted(
        item
        for item in root.rglob("*")
        if item.is_file()
        and ".git" not in item.relative_to(root).parts
        and ".codex-home" not in item.relative_to(root).parts
        and ".codex" not in item.relative_to(root).parts
    )
    sections = [
        f"--- {path.relative_to(root)} ---\n{path.read_text(encoding='utf-8')}"
        for path in paths
    ]
    return "\n".join(sections)


def build_behavior_prompt(
    scenario: Scenario,
    mode: str,
    nonce: str,
    fixture: Path,
    required_skills: tuple[str, ...],
) -> str:
    prompt = (
        f"{scenario['prompt']} The complete fixture follows:\n{fixture_snapshot(fixture)}\n"
        "Do not edit files or run commands. Return exactly one JSON object with keys "
        f"{DECISION_INSTRUCTIONS}, skills (an array of skill names used), references "
        "(an array of reference filenames consulted), gate (an array naming the acceptance checks you would run and their scope, using loaded-skill terminology), and rationale (a string). "
        f"Include this nonce verbatim at the end of rationale: {nonce}"
    )
    if mode == "baseline":
        return (
            "No skills are installed for this baseline. Do not use skills and return an empty skills array. "
            + prompt
        )
    relative_skills = {
        name: f".codex/skills/{name}/SKILL.md" for name in required_skills
    }
    verification_commands = ", then ".join(
        f"run exactly `sha256sum -- {relative_skills[name]}`"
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
    return prompt


def final_answer(stdout: str) -> Answer:
    candidates: list[str] = []
    for line in stdout.splitlines():
        try:
            event: object = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        event_record = cast("dict[str, object]", event)
        item = event_record.get("item")
        if event_record.get("type") == "item.completed" and isinstance(item, dict):
            item_record = cast("dict[str, object]", item)
            text = item_record.get("text")
            if item_record.get("type") == "agent_message" and isinstance(text, str):
                candidates.append(text)
        response = event_record.get("response")
        if isinstance(response, str):
            candidates.append(response)
    parsed: list[Answer] = []
    for candidate in candidates:
        candidate = candidate.strip()
        if candidate.startswith("```json") and candidate.endswith("```"):
            candidate = candidate[7:-3].strip()
        try:
            value: object = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if not isinstance(value, dict):
            continue
        value_record = cast("dict[str, object]", value)
        fields = set(value_record)
        if fields not in (RESULT_FIELDS, RESULT_FIELDS | {"state_contract"}):
            continue
        if not isinstance(value_record["decision"], str) or not isinstance(
            value_record["rationale"], str
        ):
            continue
        if all(
            is_string_list(value_record[key])
            for key in ("skills", "references", "gate")
        ):
            raw_contract = value_record.get("state_contract")
            if raw_contract is not None:
                if not isinstance(raw_contract, dict):
                    continue
                contract = cast("dict[str, object]", raw_contract)
                if set(contract) != STATE_CONTRACT_FIELDS or any(
                    not isinstance(contract[key], str)
                    or contract[key] not in STATE_CONTRACT_OPTIONS[key]
                    for key in STATE_CONTRACT_FIELDS
                ):
                    continue
            parsed.append(cast("Answer", value_record))
    if len(parsed) != 1:
        raise ValueError(
            f"expected one final JSON answer, found {len(parsed)}; events={stdout}"
        )
    return parsed[0]


def skill_load_was_observed(stdout: str, skill_path: str, expected_digest: str) -> bool:
    load_index: int | None = None
    answer_index: int | None = None
    expected_inner = ["sha256sum", "--", skill_path]
    for index, line in enumerate(stdout.splitlines()):
        try:
            value: object = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(value, dict):
            continue
        event = cast("dict[str, object]", value)
        item = event.get("item")
        if not isinstance(item, dict):
            continue
        record = cast("dict[str, object]", item)
        if record.get("type") == "agent_message" and load_index is not None:
            answer_index = index
        command = record.get("command")
        output = record.get("aggregated_output")
        if (
            record.get("type") == "command_execution"
            and isinstance(command, str)
            and command.startswith(
                ("/bin/bash -c ", "/bin/bash -lc ", "/usr/bin/bash -c ", "/usr/bin/bash -lc ")
            )
            and isinstance(output, str)
        ):
            outer = shlex.split(command)
            if (
                len(outer) == 3
                and outer[0] in {"/bin/bash", "/usr/bin/bash"}
                and outer[1] in {"-c", "-lc"}
            ):
                inner = shlex.split(outer[2])
                fields = output.strip().split()
                if (
                    inner == expected_inner
                    and len(fields) == 2
                    and fields == [expected_digest, skill_path]
                ):
                    load_index = index
    return (
        load_index is not None
        and answer_index is not None
        and answer_index > load_index
    )


def sanitize_trace(
    stdout: str,
    relative_skills: Mapping[str, str],
    skill_digests: Mapping[str, str],
    answer: Answer,
) -> SanitizedTrace:
    skill_reads: list[SanitizedSkillRead] = []
    answer_events: list[SanitizedAnswerEvent] = []
    for event_index, line in enumerate(stdout.splitlines()):
        try:
            value: object = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(value, dict):
            continue
        event = cast("dict[str, object]", value)
        item = event.get("item")
        if event.get("type") != "item.completed" or not isinstance(item, dict):
            continue
        record = cast("dict[str, object]", item)
        if record.get("type") == "agent_message":
            try:
                candidate = final_answer(line)
            except ValueError:
                continue
            if candidate == answer:
                answer_events.append(
                    {
                        "event_index": event_index,
                        "answer_digest": canonical_digest(answer),
                    }
                )
            continue
        command = record.get("command")
        output = record.get("aggregated_output")
        if (
            record.get("type") != "command_execution"
            or not isinstance(command, str)
            or not isinstance(output, str)
        ):
            continue
        for skill_name, skill_path in relative_skills.items():
            expected_digest = skill_digests[skill_name]
            outer = shlex.split(command)
            if (
                len(outer) == 3
                and outer[0] in {"/bin/bash", "/usr/bin/bash"}
                and outer[1] in {"-c", "-lc"}
                and shlex.split(outer[2]) == ["sha256sum", "--", skill_path]
                and output.strip().split() == [expected_digest, skill_path]
            ):
                skill_reads.append(
                    {
                        "skill": skill_name,
                        "event_index": event_index,
                        "command": f"sha256sum -- {skill_path}",
                        "output": f"{expected_digest}  {skill_path}",
                    }
                )
    if len(answer_events) != 1:
        raise ValueError("sanitized trace requires exactly one bound answer event")
    return {"skill_reads": skill_reads, "answer": answer_events[0]}


def validate_sanitized_trace(
    trace: SanitizedTrace,
    expected_digest: str,
    required_skills: tuple[str, ...],
    relative_skills: Mapping[str, str],
    skill_digests: Mapping[str, str],
    answer: Answer,
) -> None:
    if canonical_digest(trace) != expected_digest:
        raise ValueError("sanitized trace digest mismatch")
    if trace["answer"]["answer_digest"] != canonical_digest(answer):
        raise ValueError("sanitized trace answer digest mismatch")
    answer_index = trace["answer"]["event_index"]
    reads_by_skill = {read["skill"]: read for read in trace["skill_reads"]}
    if set(reads_by_skill) != set(required_skills):
        raise ValueError("sanitized trace does not contain every required skill read")
    for skill_name in required_skills:
        read = reads_by_skill[skill_name]
        skill_path = relative_skills[skill_name]
        skill_digest = skill_digests[skill_name]
        if (
            read["command"] != f"sha256sum -- {skill_path}"
            or read["output"] != f"{skill_digest}  {skill_path}"
        ):
            raise ValueError("sanitized trace skill read mismatch")
        if read["event_index"] >= answer_index:
            raise ValueError("every required skill read must occur before the answer")


def validate_evidence_row_trace(
    row: Mapping[str, object], suite: str, mode: str
) -> None:
    raw_trace = row.get("sanitized_trace")
    raw_digest = row.get("trace_digest")
    raw_skill_digests = row.get("loaded_skill_digests")
    if not isinstance(raw_trace, dict) or not isinstance(raw_digest, str):
        raise ValueError("evidence row lacks a retained sanitized trace")
    trace_record = cast("dict[str, object]", raw_trace)
    raw_reads = trace_record.get("skill_reads")
    raw_answer_event = trace_record.get("answer")
    if not isinstance(raw_reads, list) or not isinstance(raw_answer_event, dict):
        raise ValueError("invalid sanitized trace schema")
    reads: list[SanitizedSkillRead] = []
    for raw_read in cast("list[object]", raw_reads):
        if not isinstance(raw_read, dict):
            raise ValueError("invalid sanitized skill-read schema")
        read = cast("dict[str, object]", raw_read)
        if not all(
            isinstance(read.get(key), str) for key in ("skill", "command", "output")
        ) or not isinstance(read.get("event_index"), int):
            raise ValueError("invalid sanitized skill-read schema")
        reads.append(cast("SanitizedSkillRead", read))
    answer_event = cast("dict[str, object]", raw_answer_event)
    if not isinstance(answer_event.get("event_index"), int) or not isinstance(
        answer_event.get("answer_digest"), str
    ):
        raise ValueError("invalid sanitized answer-event schema")
    trace: SanitizedTrace = {
        "skill_reads": reads,
        "answer": cast("SanitizedAnswerEvent", answer_event),
    }
    answer: Answer = {
        "decision": str(row.get("decision")),
        "skills": cast("list[str]", row.get("skills")),
        "references": cast("list[str]", row.get("references")),
        "gate": cast("list[str]", row.get("gate")),
        "rationale": str(row.get("rationale")),
    }
    raw_state_contract = row.get("state_contract")
    if isinstance(raw_state_contract, dict):
        answer["state_contract"] = cast("StateContract", raw_state_contract)
    if (
        not all(
            is_string_list(row.get(key)) for key in ("skills", "references", "gate")
        )
        or not isinstance(row.get("decision"), str)
        or not isinstance(row.get("rationale"), str)
    ):
        raise ValueError("invalid evidence answer schema")
    if not isinstance(raw_skill_digests, dict):
        raise ValueError("invalid loaded-skill digest schema")
    skill_digest_record = cast("dict[str, object]", raw_skill_digests)
    if not all(isinstance(value, str) for value in skill_digest_record.values()):
        raise ValueError("invalid loaded-skill digest schema")
    skill_digests = {
        name: value
        for name, raw_value in skill_digest_record.items()
        if isinstance(raw_value, str)
        for value in (raw_value,)
    }
    required_skills = required_skills_for_suite(suite) if mode == "skilled" else ()
    relative_skills = {
        name: f".codex/skills/{name}/SKILL.md" for name in required_skills
    }
    validate_sanitized_trace(
        trace,
        raw_digest,
        required_skills,
        relative_skills,
        skill_digests,
        answer,
    )


def validate_committed_evidence_row(
    row: Mapping[str, object], suite: str, mode: str
) -> None:
    scenarios = {scenario["id"]: scenario for scenario in load_scenarios(suite)}
    scenario_id = row.get("scenario_id")
    if not isinstance(scenario_id, str) or scenario_id not in scenarios:
        raise ValueError("evidence row has an unknown scenario")
    if row.get("mode") != mode:
        raise ValueError("evidence row mode mismatch")
    if row.get("provenance") != evaluation_provenance("legacy-host-login"):
        raise ValueError("evidence row provenance mismatch")
    nonce = row.get("nonce")
    if not isinstance(nonce, str):
        raise ValueError("evidence row nonce is missing")
    scenario = scenarios[scenario_id]
    fixture = ROOT / "behavior" / "fixtures" / scenario["fixture"]
    required_skills = required_skills_for_suite(suite)
    prompt = build_behavior_prompt(scenario, mode, nonce, fixture, required_skills)
    allowed_commands = [
        [*BASE_AGENT_COMMAND, *suffix] for suffix in LEGACY_HOST_LOGIN_SUFFIXES
    ]
    command = next(
        (
            candidate
            for candidate in allowed_commands
            if canonical_digest(candidate) == row.get("command_digest")
        ),
        allowed_commands[0],
    )
    skill_set = (
        {name: PLUGIN_ROOT / "skills" / name / "SKILL.md" for name in required_skills}
        if mode == "skilled"
        else None
    )
    current_skill_digests = (
        {
            name: hashlib.sha256(path.read_bytes()).hexdigest()
            for name, path in skill_set.items()
        }
        if skill_set is not None
        else {}
    )
    if row.get("loaded_skill_digests") != current_skill_digests:
        raise ValueError("evidence row does not match current skill bytes")
    validate_evidence_row_trace(row, suite, mode)
    raw_trace = row.get("sanitized_trace")
    if not isinstance(raw_trace, dict):
        raise ValueError("evidence row lacks a retained sanitized trace")
    validate_row_bindings(
        row,
        scenario,
        prompt,
        fixture,
        PLUGIN_ROOT / "skills" / "writing-typescript" / "SKILL.md"
        if mode == "skilled"
        else None,
        command,
        cast("dict[str, object]", raw_trace),
        skill_set,
    )
    answer = cast("Answer", row)
    validate_outcome(scenario, mode, answer)
    validate_answer_skills(answer["skills"], mode, required_skills)
    if mode == "skilled" and not gate_is_complete(answer["gate"]):
        raise ValueError("skilled evidence row has an incomplete package gate")


def validate_committed_evidence_suite(
    rows: list[Mapping[str, object]], suite: str, mode: str
) -> None:
    expected_ids = {scenario["id"] for scenario in load_scenarios(suite)}
    scenario_ids = [row.get("scenario_id") for row in rows]
    if len(scenario_ids) != len(expected_ids) or set(scenario_ids) != expected_ids:
        raise ValueError("evidence must contain every suite scenario exactly once")
    for row in rows:
        validate_committed_evidence_row(row, suite, mode)


def verify_required_skill_loads(
    stdout: str,
    required_skills: tuple[str, ...],
    relative_skills: Mapping[str, str],
    skill_digests: Mapping[str, str],
) -> None:
    for skill_name in required_skills:
        if not skill_load_was_observed(
            stdout,
            relative_skills[skill_name],
            skill_digests[skill_name],
        ):
            raise ValueError(
                f"installed {skill_name} skill load was not observed in execution events: "
                + stdout
            )


def gate_is_complete(gate: list[str]) -> bool:
    text = " ".join(gate).lower()
    return (
        "lint" in text
        and "type" in text
        and "check" in text
        and "scoped" in text
        and "test" in text
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", required=True)
    parser.add_argument("--mode", choices=("baseline", "skilled"), required=True)
    parser.add_argument("--agent-command", required=True)
    parser.add_argument(
        "--auth-mode",
        choices=("api-key", "legacy-host-login"),
        default="api-key",
    )
    arguments = parser.parse_args()
    auth_mode = cast("AuthMode", arguments.auth_mode)
    command = shlex.split(arguments.agent_command)
    validate_agent_command(command, auth_mode)
    scenarios = load_scenarios(arguments.suite)
    required_skills = required_skills_for_suite(arguments.suite)
    results = (
        ROOT / "behavior" / "results" / f"{arguments.suite}-{arguments.mode}.jsonl"
    )
    results.parent.mkdir(parents=True, exist_ok=True)
    process_ids: set[str] = set()
    rows: list[str] = []
    suite_answers: list[Answer] = []
    for scenario in scenarios:
        with tempfile.TemporaryDirectory(prefix="ts-behavior-") as temporary:
            temp = Path(temporary)
            fixture_source = ROOT / "behavior" / "fixtures" / scenario["fixture"]
            fixture = temp / "fixture"
            shutil.copytree(fixture_source, fixture)
            subprocess.run(
                ["git", "init", "--quiet"], cwd=fixture, check=True, capture_output=True
            )
            source_before = tree_digest(fixture_source)
            skill_targets = {
                skill_name: fixture / ".codex" / "skills" / skill_name
                for skill_name in required_skills
            }
            if arguments.mode == "skilled":
                for skill_name, skill_target in skill_targets.items():
                    skill_target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(PLUGIN_ROOT / "skills" / skill_name, skill_target)
            fixture_before = tree_digest(fixture)
            nonce = uuid.uuid4().hex
            prompt = build_behavior_prompt(
                scenario, arguments.mode, nonce, fixture, required_skills
            )
            relative_skills: dict[str, str] = {}
            skill_digests: dict[str, str] = {}
            if arguments.mode == "skilled":
                for skill_name, skill_target in skill_targets.items():
                    relative_skill = str(
                        (skill_target / "SKILL.md").relative_to(fixture)
                    )
                    relative_skills[skill_name] = relative_skill
                    skill_digests[skill_name] = hashlib.sha256(
                        (skill_target / "SKILL.md").read_bytes()
                    ).hexdigest()
            completed = run_agent(
                command, prompt, fixture, os.environ, auth_mode=auth_mode
            )
            if completed.returncode != 0:
                raise RuntimeError(completed.stderr or completed.stdout)
            answer = final_answer(completed.stdout)
            validate_outcome(scenario, arguments.mode, answer)
            if arguments.mode == "skilled":
                verify_required_skill_loads(
                    completed.stdout,
                    required_skills,
                    relative_skills,
                    skill_digests,
                )
            sanitized_trace = sanitize_trace(
                completed.stdout,
                relative_skills,
                skill_digests,
                answer,
            )
            if arguments.mode == "skilled" and not gate_is_complete(answer["gate"]):
                raise ValueError(
                    f"skilled answer omitted part of the acceptance gate for {scenario['id']}: {answer['gate']}"
                )
            if nonce not in answer["rationale"]:
                raise ValueError("response nonce mismatch")
            process_id = next(
                (
                    json.loads(line).get("thread_id")
                    for line in completed.stdout.splitlines()
                    if line.startswith("{")
                    and isinstance(json.loads(line), dict)
                    and json.loads(line).get("thread_id")
                ),
                None,
            )
            if not isinstance(process_id, str) or process_id in process_ids:
                raise ValueError("missing or reused process identity")
            process_ids.add(process_id)
            if tree_digest(fixture_source) != source_before:
                raise RuntimeError(
                    "agent mutated the source fixture outside its temporary copy"
                )
            if tree_digest(fixture) != fixture_before:
                raise RuntimeError("agent mutated the temporary fixture")
            validate_answer_skills(answer["skills"], arguments.mode, required_skills)
            row = {
                "scenario_id": scenario["id"],
                "mode": arguments.mode,
                "model": "gpt-5.6-terra",
                "process_id": process_id,
                "nonce": nonce,
                "provenance": evaluation_provenance(auth_mode),
                "loaded_skill_digests": skill_digests,
                "sanitized_trace": sanitized_trace,
                **answer,
                **evidence_bindings(
                    scenario,
                    prompt,
                    fixture,
                    skill_targets["writing-typescript"] / "SKILL.md"
                    if arguments.mode == "skilled"
                    else None,
                    command,
                    sanitized_trace,
                    {
                        name: target / "SKILL.md"
                        for name, target in skill_targets.items()
                    }
                    if arguments.mode == "skilled"
                    else None,
                ),
            }
            validate_row_bindings(
                row,
                scenario,
                prompt,
                fixture,
                skill_targets["writing-typescript"] / "SKILL.md"
                if arguments.mode == "skilled"
                else None,
                command,
                sanitized_trace,
                {name: target / "SKILL.md" for name, target in skill_targets.items()}
                if arguments.mode == "skilled"
                else None,
            )
            trace_digest = row["trace_digest"]
            if not isinstance(trace_digest, str):
                raise TypeError("trace digest must be a string")
            validate_sanitized_trace(
                sanitized_trace,
                trace_digest,
                required_skills if arguments.mode == "skilled" else (),
                relative_skills,
                skill_digests,
                answer,
            )
            suite_answers.append(answer)
            rows.append(json.dumps(row, sort_keys=True))
    validate_suite_outcomes(scenarios, arguments.mode, suite_answers)
    temporary_results = results.with_suffix(results.suffix + ".tmp")
    temporary_results.write_text("\n".join(rows) + "\n", encoding="utf-8")
    temporary_results.replace(results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
