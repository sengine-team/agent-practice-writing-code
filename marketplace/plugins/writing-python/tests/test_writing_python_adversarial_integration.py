"""Validate writing-python's post-gate review policy and concise review contract."""

from __future__ import annotations

import json
from pathlib import Path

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
    return _skill_text().split("## Review and subagent dispatch", 1)[1]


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
    text = _review_section()
    ruff = text.index("Ruff")
    basedpyright = text.index("basedpyright", ruff)
    scoped = text.index("scoped tests", basedpyright)
    review_target = text.index("local-code-review", scoped)
    assert ruff < basedpyright < scoped < review_target


def test_skill_points_to_review_policy_local_code_review_and_python_reviewer() -> None:
    text = _review_section()
    for needle in (
        "../../review-policy.json",
        "tiny mechanical change",
        "local-code-review",
        "python-reviewer",
        "High-severity findings block completion",
        "re-run the exact gate",
    ):
        assert needle in text, f"review section missing {needle!r}"


def test_review_section_omits_uninstalled_adversarial_plugin_and_protocol_bloat() -> None:
    text = _review_section().lower()
    for obsolete in (
        "adversarial-review-reviewer",
        "security-adversarial-review",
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
