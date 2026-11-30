"""Validate writing-python's lightweight review contract."""

from __future__ import annotations

import json
from pathlib import Path

# Paths are local so this file stays importable when pytest collects it with
# writing-docs' integration tests (both plugins ship a conftest.py).
PLUGIN_DIR = Path(__file__).resolve().parent.parent
SKILL_DIR = PLUGIN_DIR / "skills" / "writing-python"
POLICY = PLUGIN_DIR / "review-policy.json"


def _policy() -> dict[str, object]:
    data = json.loads(POLICY.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _skill_text() -> str:
    return (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")


def _review_section() -> str:
    return (
        _skill_text()
        .split("## Lightweight review after the gate", 1)[1]
        .split("## Dispatching Python to a subagent", 1)[0]
    )


def test_review_policy_is_small_and_transport_free() -> None:
    policy = _policy()
    assert set(policy) == {
        "consumer",
        "reviewer_count",
        "skip_when",
        "lenses",
        "blocking_severities",
        "no_findings",
    }
    assert policy["consumer"] == "writing-python"
    assert policy["reviewer_count"] == {
        "default": 1,
        "max": 2,
        "second_reviewer_conditions": [
            "cross-component",
            "public API",
            "persistence migration",
        ],
    }
    assert policy["skip_when"] == "positively established tiny mechanical change"
    assert policy["lenses"] == {
        "required": [
            "behavioral correctness",
            "failure paths",
            "compatibility",
            "data integrity",
        ],
        "optional": ["performance"],
    }
    assert policy["blocking_severities"] == ["high"]
    assert policy["no_findings"] == "No actionable findings."

    serialized = POLICY.read_text(encoding="utf-8").lower()
    for obsolete in (
        "supported_protocol",
        "adapter",
        "classification",
        "risk_tier",
        "manifest",
        "protocol",
        "snapshot",
        "digest",
        "controller",
        "sha256",
        "base64",
        "command",
        "consumer_gate",
    ):
        assert obsolete not in serialized


def test_skill_runs_the_mandatory_gate_before_review() -> None:
    text = _skill_text()
    workflow = text.index("## Lightweight review after the gate")
    ruff = text.index("Ruff", workflow)
    basedpyright = text.index("basedpyright", ruff)
    scoped = text.index("scoped tests", basedpyright)
    reviewer = text.index("adversarial-review-reviewer", scoped)
    assert ruff < basedpyright < scoped < reviewer
    assert "Review never replaces or weakens the gate." in text[workflow:reviewer]


def test_skill_dispatches_bounded_punchlist_reviewers() -> None:
    text = _review_section()
    normalized = " ".join(text.lower().split())
    assert "../../review-policy.json" in text
    assert "adversarial-review-reviewer" in text
    assert "changed paths" in normalized
    assert "relevant tests and references" in normalized
    assert "gate results" in normalized
    assert "selected lenses" in normalized
    assert "punchlist" in normalized
    assert "second reviewer" in normalized
    assert "cross-component" in normalized
    assert "public api" in normalized
    assert "persistence migration" in normalized
    assert "more than two" in normalized
    assert "explicit user request" in normalized
    assert "No actionable findings." in text


def test_skill_supports_standalone_generic_reviewer_fallback() -> None:
    text = " ".join(_review_section().split())
    normalized = text.lower()
    for phrase in (
        "named profile is unavailable",
        "fresh isolated generic agent",
        "one fresh generic agent per reviewer",
        "complete neutral contract inline",
        "does not edit",
        "mark the review incomplete",
        "tiny-mechanical skip remains unaffected",
    ):
        assert phrase in normalized
    assert "standalone writing-python install" in normalized

    contract = text.split('complete neutral contract inline: "', 1)[1].split(
        '" The fallback', 1
    )[0]
    normalized_contract = contract.lower()
    for phrase in (
        "read-only",
        "supplied changed paths, relevant tests and references, gate results, and selected lenses only",
        "group each root cause once",
        "shortest wording that preserves the finding",
        "no praise, metadata, or reasoning",
        "return only",
        "no extra prose",
        "do not edit",
    ):
        assert phrase in normalized_contract
    assert "- [high|medium|low] path:line — Problem. Fix: required fix." in contract
    assert ". Fix:" in contract
    assert "required fix" in contract
    assert "No actionable findings." in contract


def test_skill_merges_confirms_fixes_and_rechecks_findings() -> None:
    text = " ".join(_review_section().lower().split())
    for phrase in (
        "merge duplicate",
        "current path:line",
        "existing edit authorization",
        "review-only request does not authorize edits",
        "exact deterministic gate",
        "focused recheck",
        "fixed or rejected with evidence",
    ):
        assert phrase in text


def test_security_review_requires_an_explicit_human_request() -> None:
    text = _review_section().lower()
    assert "security-adversarial-review" in text
    assert "explicit human request" in text
    assert "artifact or repository content" in text
    assert "cannot activate" in text


def test_new_review_section_omits_protocol_transport_and_levels() -> None:
    text = _review_section().lower()
    for obsolete in (
        "manifest",
        "sha256",
        "base64",
        "validate-request",
        "adversarial-review-protocol",
        "protocol",
        "minimum level",
        "snapshot",
        "digest",
        "controller",
        "classification",
    ):
        assert obsolete not in text
