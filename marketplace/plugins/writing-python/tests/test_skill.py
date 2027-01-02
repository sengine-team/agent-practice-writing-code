"""Port of test-skill.bash — validate SKILL.md frontmatter, portability, hub contract, and references."""

from __future__ import annotations

import re

import pytest
from conftest import PLUGIN_DIR, SKILL_DIR
from test_doc_examples import MARKED_DOCS

_SKILL_TEXT = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
_HOOKS_REF_TEXT = (SKILL_DIR / "references" / "hooks-and-subagents.md").read_text(
    encoding="utf-8"
)
_SAMPLE_TEXT = (SKILL_DIR / "python-conventions.sample.md").read_text(encoding="utf-8")
_ARCHITECTURE_PATH = (
    PLUGIN_DIR.parents[2] / "docs" / "architecture" / "writing-python-plugin.md"
)
_HAS_ARCHITECTURE = _ARCHITECTURE_PATH.is_file()
_ARCHITECTURE_TEXT = (
    _ARCHITECTURE_PATH.read_text(encoding="utf-8") if _HAS_ARCHITECTURE else ""
)


def test_skill_frontmatter_opens() -> None:
    """First line must be the YAML/TOML frontmatter delimiter ---."""
    assert _SKILL_TEXT.splitlines()[0] == "---", (
        "SKILL.md must start with --- frontmatter"
    )


def test_skill_frontmatter_name() -> None:
    assert re.search(r"^name: writing-python$", _SKILL_TEXT, re.MULTILINE), (
        "frontmatter must contain 'name: writing-python'"
    )


def test_skill_description_and_hub_budget() -> None:
    frontmatter = _SKILL_TEXT.split("---", 2)[1]
    assert "Positive:" in frontmatter
    assert "Negative:" in frontmatter
    assert "write-readably / edit-for-readability" in frontmatter
    assert len(_SKILL_TEXT.encode("utf-8")) <= 6_500
    for stale in (
        "writing-docs",
        "adversarial-review-reviewer",
        "gpt-5.6-terra",
        "2026-08-26",
    ):
        assert stale not in _SKILL_TEXT
        assert stale not in _HOOKS_REF_TEXT


@pytest.mark.parametrize(
    "pattern",
    [
        r"\bTodoWrite\b",
        r"\bTodoRead\b",
        r"\bWebFetch\b",
        r"\bWebSearch\b",
        r"\b(Task|Skill|Bash|Glob|Read|Write|Edit|WebFetch|WebSearch|Computer) tool\b",
        "mcp__",
    ],
)
def test_no_claudeism(pattern: str) -> None:
    """Portability: no Claude-only tool names in SKILL.md or hooks/subagents reference."""
    for text in (_SKILL_TEXT, _HOOKS_REF_TEXT):
        assert not re.search(pattern, text), (
            f"Claude-only token found: {pattern!r}"
        )


@pytest.mark.parametrize(
    "heading",
    [
        "## 1. Resolve the gate",
        "## 2. Run it — tiered",
        "## 3. Type it right the first time",
        "## 4. Suppression policy",
        "## Load only the needed reference",
        "## Review and subagent dispatch",
    ],
)
def test_skill_section_headings_present(heading: str) -> None:
    assert heading in _SKILL_TEXT, f"SKILL.md missing required heading: {heading!r}"


def test_skill_scoped_serial_and_perf_pointer() -> None:
    assert re.search(r"SCOPED", _SKILL_TEXT, re.IGNORECASE)
    assert re.search(r"SERIALLY", _SKILL_TEXT, re.IGNORECASE)
    assert "performance-budgets" in _SKILL_TEXT


def test_skill_suppression_policy() -> None:
    assert re.search(r"rarely, ever", _SKILL_TEXT, re.IGNORECASE)


def test_skill_typing_advanced_pointer() -> None:
    assert "python-typing-advanced.md" in _SKILL_TEXT


def test_subagent_dispatch_contract() -> None:
    assert "python-implementer" in _SKILL_TEXT
    assert "python-reviewer" in _SKILL_TEXT
    assert "~/.codex/agents/" in _SKILL_TEXT
    assert "personal scope only" in _SKILL_TEXT
    assert "resolve_gate.sh --run" in _SKILL_TEXT
    assert "references/hooks-and-subagents.md" in _SKILL_TEXT

    assert "spawn_agent" in _HOOKS_REF_TEXT
    assert "personal scope only" in _HOOKS_REF_TEXT
    assert "(personal) or" not in _SKILL_TEXT
    assert "(personal) or" not in _HOOKS_REF_TEXT
    assert "vendor" in _HOOKS_REF_TEXT
    assert "no installer" not in _HOOKS_REF_TEXT.lower()
    assert "`hooks/codex/install_codex_hooks.sh` copies" in _HOOKS_REF_TEXT
    assert "`codex plugin add` does not" in _HOOKS_REF_TEXT


def test_skill_silence_not_green() -> None:
    assert re.search(r"unknown|not green|never DONE", _SKILL_TEXT, re.IGNORECASE)


def test_skill_config_as_spec() -> None:
    assert re.search(r"project.*(gate|settings)|config-as-spec", _SKILL_TEXT, re.IGNORECASE)


def test_skill_run_not_sole_done() -> None:
    assert "scoped" in _SKILL_TEXT.lower() or "project" in _SKILL_TEXT.lower()
    assert re.search(
        r"backstop|not (sufficient|DONE)|alone is not DONE",
        _SKILL_TEXT,
        re.IGNORECASE,
    )


def test_skill_hooks_opt_in_marker() -> None:
    assert ".claude/writing-python-gate.local" in _SKILL_TEXT
    assert re.search(r"refuse|tracked", _SKILL_TEXT, re.IGNORECASE)
    assert re.search(r"advisory|PostToolUse|style-autofix|format", _SKILL_TEXT, re.IGNORECASE)


def test_hooks_reference_documents_plugin_owned_codex_hooks() -> None:
    assert "plugin-owned" in _HOOKS_REF_TEXT
    assert "hooks/codex/hooks.json" in _HOOKS_REF_TEXT
    assert "systemMessage" in _HOOKS_REF_TEXT
    assert re.search(r"UI|event-stream", _HOOKS_REF_TEXT, re.IGNORECASE)
    assert re.search(r"not model-visible", _HOOKS_REF_TEXT, re.IGNORECASE)
    assert not re.search(
        r"install(?: the)? managed block.*install_codex_hooks\.sh.*into",
        _HOOKS_REF_TEXT,
        re.IGNORECASE | re.DOTALL,
    )


@pytest.mark.parametrize("text", [_HOOKS_REF_TEXT, _SAMPLE_TEXT])
def test_codex_hook_changes_require_fresh_session_and_approval(text: str) -> None:
    assert "fresh session" in text
    assert "approve changed plugin hook definitions in `/hooks`" in text


def test_hooks_reference_documents_cross_host_python_touch_guard() -> None:
    assert re.search(r"same (host|host,).*repo.*session", _HOOKS_REF_TEXT, re.IGNORECASE | re.DOTALL)
    assert re.search(r"existing .*\.py|existing Python", _HOOKS_REF_TEXT, re.IGNORECASE)
    assert re.search(r"one[- ]shot", _HOOKS_REF_TEXT, re.IGNORECASE)
    assert re.search(r"Bash[- ]only.*silent", _HOOKS_REF_TEXT, re.IGNORECASE | re.DOTALL)
    assert re.search(r"Claude.*Grok", _HOOKS_REF_TEXT, re.IGNORECASE | re.DOTALL)


@pytest.mark.parametrize(
    "text",
    [_HOOKS_REF_TEXT, _SAMPLE_TEXT] + ([_ARCHITECTURE_TEXT] if _HAS_ARCHITECTURE else []),
)
def test_python_touch_ledger_is_distinct_from_persistent_opt_in(text: str) -> None:
    assert "opt-in marker is persistent" in text
    assert "Python-touch ledger entry is one-shot" in text
    assert "marker is one-shot" not in text


def test_hooks_reference_qualifies_stop_command_ownership() -> None:
    assert "Stop adds no path arguments and inserts no `uv sync`" in _HOOKS_REF_TEXT
    assert re.search(r"recognized `uv run <checker>`\s+recipe", _HOOKS_REF_TEXT)
    assert re.search(r"Makefile and unknown recipes are\s+project-owned", _HOOKS_REF_TEXT)
    assert "may sync, fetch, or install" in _HOOKS_REF_TEXT
    assert "as-is (no path args, no `uv sync`)" not in _HOOKS_REF_TEXT


_JUDGMENT_PHRASES = ("Literal", "O(1)", "check_python_ast.py", "overmock")


@pytest.mark.parametrize("phrase", _JUDGMENT_PHRASES)
def test_skill_behavior_bullet_phrase(phrase: str) -> None:
    assert phrase in _SKILL_TEXT, f"SKILL.md missing judgment/AST phrase {phrase!r}"


def test_skill_prunes_gate_enforced_behavior_claim() -> None:
    assert "These are not ruff/basedpyright-enforced" not in _SKILL_TEXT
    for code in ("S110", "BLE001", "PGH003"):
        assert code in _SKILL_TEXT


def test_skill_behavior_pointer() -> None:
    assert "python-behavior.md" in _SKILL_TEXT


def test_python_behavior_exists() -> None:
    assert (SKILL_DIR / "python-behavior.md").is_file()


def test_python_behavior_has_enough_python_blocks() -> None:
    blocks = re.findall(r"```python\n", (SKILL_DIR / "python-behavior.md").read_text())
    assert len(blocks) >= 6


def test_skill_testing_pointer() -> None:
    assert "python-testing.md" in _SKILL_TEXT


def test_python_testing_exists() -> None:
    assert (SKILL_DIR / "python-testing.md").is_file()


def test_skill_brownfield_pointer() -> None:
    assert "python-brownfield.md" in _SKILL_TEXT


def test_python_brownfield_exists() -> None:
    assert (SKILL_DIR / "python-brownfield.md").is_file()


@pytest.mark.parametrize(
    "topic",
    ["ANN", "gradual", "whole-tree", "known-first-party", "writing-python-gate.local", "config-as-spec"],
)
def test_python_brownfield_covers_topic(topic: str) -> None:
    assert topic in (SKILL_DIR / "python-brownfield.md").read_text()


def test_skill_fastapi_pointer() -> None:
    assert "python-fastapi.md" in _SKILL_TEXT


def test_python_fastapi_exists() -> None:
    assert (SKILL_DIR / "python-fastapi.md").is_file()


@pytest.mark.parametrize(
    "phrase",
    ["Hard non-goals", "scaffold", "auth", "ORM", "Depends", "B008", "lifespan", "response_model", "async"],
)
def test_python_fastapi_covers_phrase(phrase: str) -> None:
    assert phrase in (SKILL_DIR / "python-fastapi.md").read_text()


def test_python_fastapi_hard_non_goals_section() -> None:
    text = (SKILL_DIR / "python-fastapi.md").read_text()
    assert re.search(r"hard non-goals", text, re.IGNORECASE)
    assert re.search(r"scaffold", text, re.IGNORECASE)
    assert re.search(r"auth", text, re.IGNORECASE)
    assert re.search(r"\bORM\b", text)


def test_skill_cli_pointer() -> None:
    assert "python-cli.md" in _SKILL_TEXT


def test_python_cli_exists() -> None:
    assert (SKILL_DIR / "python-cli.md").is_file()


@pytest.mark.parametrize(
    "phrase",
    ["Hard non-goals", "exit", "argparse", "Click", "Typer", "import-time", "stdout", "logging", "B008"],
)
def test_python_cli_covers_phrase(phrase: str) -> None:
    assert phrase in (SKILL_DIR / "python-cli.md").read_text()


def test_python_cli_hard_non_goals_section() -> None:
    text = (SKILL_DIR / "python-cli.md").read_text()
    assert re.search(r"hard non-goals", text, re.IGNORECASE)
    assert re.search(r"craft only", text, re.IGNORECASE)
    assert re.search(r"app framework|framework product", text, re.IGNORECASE)
    assert re.search(r"packag", text, re.IGNORECASE)


@pytest.mark.parametrize("name", ["python-contracts.md", "python-premortem.md", "python-astral.md"])
def test_skill_sibling_lazy_pointer(name: str) -> None:
    assert name in _SKILL_TEXT


@pytest.mark.parametrize("name", ["python-contracts.md", "python-premortem.md", "python-astral.md"])
def test_sibling_lazy_doc_exists(name: str) -> None:
    assert (SKILL_DIR / name).is_file()


def test_python_contracts_non_goals() -> None:
    text = (SKILL_DIR / "python-contracts.md").read_text()
    assert re.search(r"hard non-goals", text, re.IGNORECASE)
    assert "precondition" in text.lower()


def test_python_premortem_five_questions() -> None:
    text = (SKILL_DIR / "python-premortem.md").read_text()
    assert re.search(r"hard non-goals", text, re.IGNORECASE)
    assert "roll back" in text.lower() or "rollback" in text.lower()


def test_python_astral_not_second_gate() -> None:
    text = (SKILL_DIR / "python-astral.md").read_text()
    assert "docs.astral.sh" in text
    assert re.search(r"not a second gate|second gate", text, re.IGNORECASE)


@pytest.mark.parametrize(
    "name",
    ["python-versions.md", "python-iteration.md", "python-datastructures.md", "python-idioms.md"],
)
def test_skill_points_at_every_new_reference(name: str) -> None:
    assert name in _SKILL_TEXT


def test_every_marked_doc_exists() -> None:
    missing = [name for name in MARKED_DOCS if not (SKILL_DIR / name).is_file()]
    assert not missing, f"declared in MARKED_DOCS but absent from disk: {missing}"


def test_skill_tells_the_reader_to_check_requires_python() -> None:
    assert "requires-python" in _SKILL_TEXT
