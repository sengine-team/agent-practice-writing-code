"""Validate the agent definition files under agents/."""

from __future__ import annotations

import re
import tomllib

import pytest
from conftest import PLUGIN_DIR
from spec_support import SPEC_ABSENT_REASON, SPEC_PATH, spec_table_cells

AGENTS_DIR = PLUGIN_DIR / "agents"

_AGENT_NAMES = ("cpp-implementer", "cpp-reviewer")
# Codex counterpart to the Claude agents' `model: sonnet` tier alias.
CODEX_MODEL = "gpt-5.6-terra"
NO_FINDINGS_SENTINEL = "No actionable findings."


def _load_agent(name: str) -> tuple[str, dict[str, str]]:
    """Return (full_text, frontmatter_fields) for an agent file.

    Frontmatter is parsed as simple key: value lines between the opening and
    closing ``---`` delimiters; multi-line values are not supported here.
    """
    path = AGENTS_DIR / f"{name}.md"
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    assert lines[0] == "---", f"{name}.md must open with ---"

    close_idx = next(
        (i for i, ln in enumerate(lines[1:], start=1) if ln.strip() == "---"),
        None,
    )
    assert close_idx is not None, f"{name}.md frontmatter is never closed"

    fm: dict[str, str] = {}
    for ln in lines[1:close_idx]:
        if ":" in ln:
            k, _, v = ln.partition(":")
            fm[k.strip()] = v.strip()

    return text, fm


def _load_agent_toml(name: str) -> dict[str, object]:
    """Return the parsed TOML dict for agents/<name>.toml."""
    path = AGENTS_DIR / f"{name}.toml"
    with path.open("rb") as fh:
        return tomllib.load(fh)


def _agent_md_body(name: str) -> str:
    text = (AGENTS_DIR / f"{name}.md").read_text(encoding="utf-8")
    lines = text.splitlines()
    close_idx = next(
        i for i, ln in enumerate(lines[1:], start=1) if ln.strip() == "---"
    )
    return "\n".join(lines[close_idx + 1 :])


def _agent_toml_instructions(name: str) -> str:
    return str(_load_agent_toml(name).get("developer_instructions", ""))


def _normalised(text: str) -> str:
    return " ".join(text.split())


def _body(name: str, kind: str) -> str:
    return _agent_md_body(name) if kind == "md" else _agent_toml_instructions(name)


# ---------------------------------------------------------------------------
# All four agent files exist
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_md_exists(name: str) -> None:
    path = AGENTS_DIR / f"{name}.md"
    assert path.exists(), f"missing agent file: {path}"


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_toml_exists(name: str) -> None:
    path = AGENTS_DIR / f"{name}.toml"
    assert path.exists(), f"missing Codex agent TOML: {path}"


# ---------------------------------------------------------------------------
# Markdown agent frontmatter
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_frontmatter_opens(name: str) -> None:
    text = (AGENTS_DIR / f"{name}.md").read_text(encoding="utf-8")
    assert text.splitlines()[0] == "---", f"{name}.md must start with --- frontmatter"


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_frontmatter_name_matches_filename(name: str) -> None:
    _, fm = _load_agent(name)
    assert fm.get("name") == name, (
        f"{name}.md: frontmatter 'name:' must be '{name}', got {fm.get('name')!r}"
    )


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_frontmatter_description_nonempty(name: str) -> None:
    _, fm = _load_agent(name)
    assert fm.get("description"), f"{name}.md: 'description:' must be non-empty"


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_frontmatter_tools_includes_skill(name: str) -> None:
    _, fm = _load_agent(name)
    tools_line = fm.get("tools", "")
    assert "Skill" in tools_line, (
        f"{name}.md: frontmatter 'tools:' must include 'Skill', got {tools_line!r}"
    )


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_claude_md_pins_sonnet_model(name: str) -> None:
    _, fm = _load_agent(name)
    assert fm.get("model") == "sonnet", (
        f"{name}.md: frontmatter 'model:' must be 'sonnet', got {fm.get('model')!r}"
    )


def test_implementer_tools_includes_edit() -> None:
    _, fm = _load_agent("cpp-implementer")
    tools = [t.strip() for t in fm.get("tools", "").split(",")]
    assert "Edit" in tools, f"cpp-implementer tools must include 'Edit', got {tools!r}"
    assert "Write" in tools, (
        f"cpp-implementer tools must include 'Write', got {tools!r}"
    )


def test_reviewer_has_no_edit_tools() -> None:
    _, fm = _load_agent("cpp-reviewer")
    tools = [t.strip() for t in fm.get("tools", "").split(",")]
    for forbidden in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        assert forbidden not in tools, (
            f"cpp-reviewer is read-only; tools must not include {forbidden!r}: {tools!r}"
        )
    assert set(tools) == {"Read", "Grep", "Glob", "Bash", "Skill"}


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_body_mentions_writing_cpp(name: str) -> None:
    text, _ = _load_agent(name)
    assert "writing-cpp" in text, (
        f"{name}.md: body must mention 'writing-cpp' to prove skill deference"
    )


# ---------------------------------------------------------------------------
# Codex TOML agents
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_parses(name: str) -> None:
    data = _load_agent_toml(name)
    assert isinstance(data, dict), f"{name}.toml did not parse to a dict"


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_name_matches_filename(name: str) -> None:
    data = _load_agent_toml(name)
    assert data.get("name") == name, (
        f"{name}.toml: 'name' must be '{name}', got {data.get('name')!r}"
    )


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_description_nonempty(name: str) -> None:
    data = _load_agent_toml(name)
    assert data.get("description"), f"{name}.toml: 'description' must be non-empty"


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_developer_instructions_nonempty_and_defers(name: str) -> None:
    instructions = _agent_toml_instructions(name)
    assert instructions, f"{name}.toml: 'developer_instructions' must be non-empty"
    assert "writing-cpp" in instructions, (
        f"{name}.toml: 'developer_instructions' must mention 'writing-cpp'"
    )


def test_codex_toml_reviewer_sandbox_mode() -> None:
    data = _load_agent_toml("cpp-reviewer")
    assert data.get("sandbox_mode") == "read-only", (
        f"cpp-reviewer.toml: 'sandbox_mode' must be 'read-only', "
        f"got {data.get('sandbox_mode')!r}"
    )


def test_codex_toml_implementer_no_sandbox_mode() -> None:
    data = _load_agent_toml("cpp-implementer")
    assert "sandbox_mode" not in data, (
        "cpp-implementer.toml must not set 'sandbox_mode' because it needs write access"
    )


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_pins_both_tier_and_reasoning_effort(name: str) -> None:
    data = _load_agent_toml(name)
    assert data.get("model_reasoning_effort") == "high", (
        f"{name}.toml: 'model_reasoning_effort' must be 'high', "
        f"got {data.get('model_reasoning_effort')!r}"
    )
    assert data.get("model") == CODEX_MODEL, (
        f"{name}.toml must pin 'model' to {CODEX_MODEL!r}; got {data.get('model')!r}"
    )


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_markdown_and_toml_agents_carry_the_same_instructions(name: str) -> None:
    md = _normalised(_agent_md_body(name))
    toml = _normalised(_agent_toml_instructions(name))
    assert md, f"{name}.md body is empty"
    assert md == toml, f"{name}: the .md body and the .toml instructions differ"


# ---------------------------------------------------------------------------
# Reviewer punchlist contract, both formats
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["md", "toml"])
def test_reviewer_no_findings_sentinel_is_exact(kind: str) -> None:
    assert NO_FINDINGS_SENTINEL in _body("cpp-reviewer", kind)


@pytest.mark.parametrize("kind", ["md", "toml"])
def test_reviewer_uses_the_ordinary_cpp_punchlist_contract(kind: str) -> None:
    text = _normalised(_body("cpp-reviewer", kind)).lower()
    for phrase in (
        "changed paths",
        "relevant tests and references",
        "deterministic gate results",
        "selected lenses",
        "group one root cause once",
        "shortest wording that preserves the finding",
        "no actionable findings.",
        "do not edit",
    ):
        assert phrase in text, f"reviewer.{kind} lacks {phrase!r}"
    assert "- [high|medium|low] path:line — problem. fix: required fix." in text


@pytest.mark.parametrize("kind", ["md", "toml"])
def test_reviewer_scans_for_every_suppression_shape(kind: str) -> None:
    text = _body("cpp-reviewer", kind)
    for needle in (
        "NOLINT",
        "#pragma",
        "-Wno-",
        "reinterpret_cast",
        "const_cast",
        "memcpy",
        "placement `new`",
        "// INVARIANT:",
        "catch (...)",
    ):
        assert needle in text, f"reviewer.{kind} lacks suppression shape {needle!r}"


# ---------------------------------------------------------------------------
# Implementer content, both formats
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["md", "toml"])
def test_implementer_resolves_the_gate_and_reports_config(kind: str) -> None:
    text = _body("cpp-implementer", kind)
    for needle in (
        "resolve_gate.sh",
        "cpp-conventions.toml",
        "ask:",
        "--run",
        "config:",
        "note:",
        "--no-tests=error",
    ):
        assert needle in text, f"implementer.{kind} lacks {needle!r}"


@pytest.mark.parametrize("kind", ["md", "toml"])
def test_implementer_names_the_eight_traps(kind: str) -> None:
    text = _body("cpp-implementer", kind)
    assert "eight traps" in text.lower()
    for fragment in (
        "new` and `delete`",
        "shared_ptr",
        "string_view",
        "use after move",
        "special members",
        "invalidation",
        "auto",
        "[this]",
    ):
        assert fragment.lower() in text.lower(), (
            f"implementer.{kind} lacks trap fragment {fragment!r}"
        )


@pytest.mark.parametrize("kind", ["md", "toml"])
def test_implementer_states_the_nolint_rule_and_project_rules_win(kind: str) -> None:
    text = _body("cpp-implementer", kind)
    assert "// NOLINT(check-name): reason" in text
    assert "five" in text.lower()
    assert "never edit a project's config" in text.lower()
    assert "project's own rules win" in text.lower()
    assert "sanitizer" in text.lower()
    assert "never run" in text.lower()


@pytest.mark.parametrize("kind", ["md", "toml"])
def test_override_table_rows_appear_in_the_implementer(kind: str) -> None:
    if not SPEC_PATH.is_file():
        pytest.skip(SPEC_ABSENT_REASON)
    cells = spec_table_cells()
    assert len(cells) == 14, cells
    text = _normalised(_body("cpp-implementer", kind))
    for cell in cells:
        assert cell in text, f"override table cell missing from implementer: {cell!r}"


@pytest.mark.parametrize("name", _AGENT_NAMES)
@pytest.mark.parametrize("kind", ["md", "toml"])
def test_agents_name_no_sibling_repo_and_use_no_first_person(
    name: str, kind: str
) -> None:
    text = _body(name, kind)
    assert "shared-" + "devtools" not in text
    assert not re.search(r"\b(I|I'm|I'll|my|me)\b", text), "first person in agent text"
