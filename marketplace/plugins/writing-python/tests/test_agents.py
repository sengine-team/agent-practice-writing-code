"""Validate agent definition files under agents/ for structure and skill-deference."""

from __future__ import annotations

import tomllib

import pytest
from conftest import PLUGIN_DIR

AGENTS_DIR = PLUGIN_DIR / "agents"

_AGENT_NAMES = ("python-implementer", "python-reviewer")
# Codex counterpart to the Claude agents' `model: sonnet` tier alias.
CODEX_MODEL = "gpt-5.6-terra"


def _load_agent(name: str) -> tuple[str, dict[str, str]]:
    """Return (full_text, frontmatter_fields) for an agent file.

    Frontmatter is parsed as simple key: value lines between the opening and
    closing ``---`` delimiters; multi-line values are not supported here.
    """
    path = AGENTS_DIR / f"{name}.md"
    text = path.read_text()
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


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_file_exists(name: str) -> None:
    """agents/<name>.md must exist under PLUGIN_DIR."""
    path = AGENTS_DIR / f"{name}.md"
    assert path.exists(), f"missing agent file: {path}"


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_frontmatter_opens(name: str) -> None:
    """Agent file must start with a --- frontmatter block."""
    path = AGENTS_DIR / f"{name}.md"
    text = path.read_text()
    assert text.splitlines()[0] == "---", f"{name}.md must start with --- frontmatter"


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_frontmatter_name_matches_filename(name: str) -> None:
    """frontmatter name: must equal the filename stem."""
    _, fm = _load_agent(name)
    assert fm.get("name") == name, (
        f"{name}.md: frontmatter 'name:' must be '{name}', got {fm.get('name')!r}"
    )


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_frontmatter_description_nonempty(name: str) -> None:
    """frontmatter description: must be non-empty."""
    _, fm = _load_agent(name)
    desc = fm.get("description", "")
    assert desc, f"{name}.md: frontmatter 'description:' must be non-empty"


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_frontmatter_tools_includes_skill(name: str) -> None:
    """frontmatter tools: must include Skill."""
    _, fm = _load_agent(name)
    tools_line = fm.get("tools", "")
    assert "Skill" in tools_line, (
        f"{name}.md: frontmatter 'tools:' must include 'Skill', got {tools_line!r}"
    )


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_body_mentions_writing_python(name: str) -> None:
    """Body must mention writing-python to prove it defers to the skill."""
    text, _ = _load_agent(name)
    assert "writing-python" in text, (
        f"{name}.md: body must mention 'writing-python' to prove skill deference"
    )


def test_implementer_tools_includes_edit() -> None:
    """python-implementer must include Edit in tools (it implements, not read-only)."""
    _, fm = _load_agent("python-implementer")
    tools_line = fm.get("tools", "")
    assert "Edit" in tools_line, (
        f"python-implementer tools must include 'Edit', got {tools_line!r}"
    )


def test_reviewer_tools_excludes_edit_and_write() -> None:
    """python-reviewer must NOT include Edit or Write in tools (read-only)."""
    _, fm = _load_agent("python-reviewer")
    tools_line = fm.get("tools", "")
    assert "Edit" not in tools_line, (
        f"python-reviewer tools must NOT include 'Edit' (read-only), got {tools_line!r}"
    )
    assert "Write" not in tools_line, (
        f"python-reviewer tools must NOT include 'Write' (read-only), got {tools_line!r}"
    )


@pytest.mark.parametrize("kind", ["md", "toml"])
def test_reviewer_uses_the_ordinary_python_punchlist_contract(kind: str) -> None:
    text = " ".join(_source_text("python-reviewer", kind).lower().split())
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
        assert phrase in text
    assert "- [high|medium|low] path:line — problem. fix: required fix." in text
    assert "manifest" not in text
    assert "state transitions" not in text


# ---------------------------------------------------------------------------
# Codex TOML agent assertions
# ---------------------------------------------------------------------------


def _load_agent_toml(name: str) -> dict[str, object]:
    """Return the parsed TOML dict for agents/<name>.toml."""
    path = AGENTS_DIR / f"{name}.toml"
    with path.open("rb") as fh:
        return tomllib.load(fh)


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_exists(name: str) -> None:
    """agents/<name>.toml must exist alongside the Claude .md counterpart."""
    path = AGENTS_DIR / f"{name}.toml"
    assert path.exists(), f"missing Codex agent TOML: {path}"


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_parses(name: str) -> None:
    """agents/<name>.toml must be valid TOML."""
    data = _load_agent_toml(name)
    assert isinstance(data, dict), f"{name}.toml did not parse to a dict"


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_name_matches_filename(name: str) -> None:
    """TOML 'name' field must equal the filename stem."""
    data = _load_agent_toml(name)
    assert data.get("name") == name, (
        f"{name}.toml: 'name' must be '{name}', got {data.get('name')!r}"
    )


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_description_nonempty(name: str) -> None:
    """TOML 'description' field must be non-empty."""
    data = _load_agent_toml(name)
    desc = data.get("description", "")
    assert desc, f"{name}.toml: 'description' must be non-empty"


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_developer_instructions_nonempty_and_defers(name: str) -> None:
    """TOML 'developer_instructions' must be non-empty and mention writing-python."""
    data = _load_agent_toml(name)
    instructions = data.get("developer_instructions", "")
    assert instructions, f"{name}.toml: 'developer_instructions' must be non-empty"
    assert "writing-python" in str(instructions), (
        f"{name}.toml: 'developer_instructions' must mention 'writing-python' to defer to the skill"
    )


def test_codex_toml_reviewer_sandbox_mode() -> None:
    """python-reviewer.toml must set sandbox_mode = 'read-only'."""
    data = _load_agent_toml("python-reviewer")
    assert data.get("sandbox_mode") == "read-only", (
        f"python-reviewer.toml: 'sandbox_mode' must be 'read-only', got {data.get('sandbox_mode')!r}"
    )


def test_codex_toml_implementer_no_sandbox_mode() -> None:
    """python-implementer.toml must NOT set sandbox_mode (needs write access)."""
    data = _load_agent_toml("python-implementer")
    assert "sandbox_mode" not in data, (
        "python-implementer.toml must not set 'sandbox_mode' — it needs write access"
    )


# ---------------------------------------------------------------------------
# Model specification — both hosts pin the mid tier, in each one's own spelling,
# and the spellings must NOT be crossed. Claude .md agents use the tier alias
# 'model: sonnet'; Codex .toml agents use the slug 'gpt-5.6-terra' plus an
# explicit reasoning effort. Without the Codex pin, a spawned agent inherits the
# session flagship; without the effort pin, it drops to Terra's 'medium' default.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_claude_md_pins_sonnet_model(name: str) -> None:
    """Both Claude .md agents must set frontmatter 'model: sonnet'."""
    _, fm = _load_agent(name)
    assert fm.get("model") == "sonnet", (
        f"{name}.md: frontmatter 'model:' must be 'sonnet', got {fm.get('model')!r}"
    )


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_pins_both_tier_and_reasoning_effort(name: str) -> None:
    """Both Codex .toml agents pin 'gpt-5.6-terra' and model_reasoning_effort='high'."""
    data = _load_agent_toml(name)
    assert data.get("model_reasoning_effort") == "high", (
        f"{name}.toml: 'model_reasoning_effort' must be 'high', "
        f"got {data.get('model_reasoning_effort')!r}"
    )
    assert data.get("model") == CODEX_MODEL, (
        f"{name}.toml must pin 'model' to {CODEX_MODEL!r} — otherwise Codex "
        f"falls through to the session flagship, and the 'gpt-5.6' alias routes "
        f"to Sol; got {data.get('model')!r}"
    )


_IMPLEMENTER_KEYWORDS = (
    "@override",
    "collections.abc",
    "-> None",
    "cast",
    "Any",
    "TYPE_CHECKING",
    "check_python_ast.py",
)
_IMPLEMENTER_BEHAVIOR_KEYWORDS = ("Literal", "O(1)", "overmock")
_REVIEWER_KEYWORDS = ("cast", "type: ignore", "Any", "check_python_ast.py")
_REVIEWER_BEHAVIOR_KEYWORDS = ("Literal", "O(1)", "overmock")


def _agent_md_body(name: str) -> str:
    lines = (AGENTS_DIR / f"{name}.md").read_text().splitlines()
    close_idx = next(i for i, ln in enumerate(lines[1:], start=1) if ln.strip() == "---")
    return "\n".join(lines[close_idx + 1 :])


def _agent_toml_instructions(name: str) -> str:
    return str(_load_agent_toml(name).get("developer_instructions", ""))


def _present(text: str, keywords: tuple[str, ...]) -> set[str]:
    return {kw for kw in keywords if kw in text}


_IMPL_SOURCES = (
    ("python-implementer.md body", "python-implementer", "md"),
    ("python-implementer.toml developer_instructions", "python-implementer", "toml"),
)
_REV_SOURCES = (
    ("python-reviewer.md body", "python-reviewer", "md"),
    ("python-reviewer.toml developer_instructions", "python-reviewer", "toml"),
)


def _source_text(name: str, kind: str) -> str:
    return _agent_md_body(name) if kind == "md" else _agent_toml_instructions(name)


@pytest.mark.parametrize(("label", "name", "kind"), _IMPL_SOURCES)
@pytest.mark.parametrize("keyword", _IMPLEMENTER_KEYWORDS)
def test_implementer_keyword_coverage(label: str, name: str, kind: str, keyword: str) -> None:
    assert keyword in _source_text(name, kind), f"{label}: missing {keyword!r}"


@pytest.mark.parametrize(("label", "name", "kind"), _IMPL_SOURCES)
@pytest.mark.parametrize("keyword", _IMPLEMENTER_BEHAVIOR_KEYWORDS)
def test_implementer_behavior_keyword_coverage(label: str, name: str, kind: str, keyword: str) -> None:
    assert keyword in _source_text(name, kind), f"{label}: missing {keyword!r}"


@pytest.mark.parametrize(("label", "name", "kind"), _REV_SOURCES)
@pytest.mark.parametrize("keyword", _REVIEWER_KEYWORDS)
def test_reviewer_keyword_coverage(label: str, name: str, kind: str, keyword: str) -> None:
    assert keyword in _source_text(name, kind), f"{label}: missing {keyword!r}"


@pytest.mark.parametrize(("label", "name", "kind"), _REV_SOURCES)
@pytest.mark.parametrize("keyword", _REVIEWER_BEHAVIOR_KEYWORDS)
def test_reviewer_behavior_keyword_coverage(label: str, name: str, kind: str, keyword: str) -> None:
    assert keyword in _source_text(name, kind), f"{label}: missing {keyword!r}"


@pytest.mark.parametrize(("label", "name", "kind"), _REV_SOURCES)
def test_reviewer_prunes_checker_enforced_mechanical_prose(label: str, name: str, kind: str) -> None:
    text = _source_text(name, kind)
    for pruned in ("UP035", "bare except", "import-time"):
        assert pruned not in text, f"{label}: checker-enforced prose {pruned!r} should stay pruned"


def test_implementer_md_toml_keyword_equivalence() -> None:
    keys = _IMPLEMENTER_KEYWORDS + _IMPLEMENTER_BEHAVIOR_KEYWORDS
    assert _present(_agent_md_body("python-implementer"), keys) == _present(_agent_toml_instructions("python-implementer"), keys)


def test_reviewer_md_toml_keyword_equivalence() -> None:
    keys = _REVIEWER_KEYWORDS + _REVIEWER_BEHAVIOR_KEYWORDS
    assert _present(_agent_md_body("python-reviewer"), keys) == _present(_agent_toml_instructions("python-reviewer"), keys)


@pytest.mark.parametrize(("label", "name", "kind"), _IMPL_SOURCES)
def test_implementer_done_silence_parity(label: str, name: str, kind: str) -> None:
    text = _source_text(name, kind).lower()
    assert "scoped" in text
    assert "gate" in text
    assert "hook" in text or "advisory" in text
    assert "silence" in text or "done" in text


@pytest.mark.parametrize(("label", "name", "kind"), _REV_SOURCES)
def test_reviewer_done_silence_parity(label: str, name: str, kind: str) -> None:
    text = _source_text(name, kind).lower()
    assert "scoped" in text
    assert "gate" in text
    assert "hook" in text or "advisory" in text
    assert any(w in text for w in ("missing", "silence", "not a pass", "not pass"))
