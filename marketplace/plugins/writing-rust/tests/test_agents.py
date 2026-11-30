"""Validate agent definition files under agents/ and the dispatch grant."""

from __future__ import annotations

import re
import tomllib

import pytest
from conftest import PLUGIN_DIR

AGENTS_DIR = PLUGIN_DIR / "agents"
DISPATCH_GRANT = PLUGIN_DIR / "instructions" / "subagent-dispatch.md"

_AGENT_NAMES = ("rust-implementer", "rust-reviewer")
# Codex counterpart to the Claude agents' `model: sonnet` tier alias.
CODEX_MODEL = "gpt-5.6-terra"
NO_FINDINGS_SENTINEL = "No actionable findings."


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


def _load_agent_toml(name: str) -> dict[str, object]:
    """Return the parsed TOML dict for agents/<name>.toml."""
    path = AGENTS_DIR / f"{name}.toml"
    with path.open("rb") as fh:
        return tomllib.load(fh)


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


def test_dispatch_grant_exists() -> None:
    assert DISPATCH_GRANT.exists(), f"missing dispatch grant: {DISPATCH_GRANT}"


# ---------------------------------------------------------------------------
# Markdown agent frontmatter
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_frontmatter_opens(name: str) -> None:
    text = (AGENTS_DIR / f"{name}.md").read_text()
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
    _, fm = _load_agent(name)
    desc = fm.get("description", "")
    assert desc, f"{name}.md: frontmatter 'description:' must be non-empty"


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
    """rust-implementer must include Edit in tools (it implements, not read-only)."""
    _, fm = _load_agent("rust-implementer")
    tools_line = fm.get("tools", "")
    assert "Edit" in tools_line, (
        f"rust-implementer tools must include 'Edit', got {tools_line!r}"
    )


def test_reviewer_tools_excludes_edit_and_write() -> None:
    """rust-reviewer must NOT include Edit or Write in tools (read-only)."""
    _, fm = _load_agent("rust-reviewer")
    tools_line = fm.get("tools", "")
    assert "Edit" not in tools_line, (
        f"rust-reviewer tools must NOT include 'Edit' (read-only), got {tools_line!r}"
    )
    assert "Write" not in tools_line, (
        f"rust-reviewer tools must NOT include 'Write' (read-only), got {tools_line!r}"
    )


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_agent_body_mentions_writing_rust(name: str) -> None:
    """Body must mention writing-rust to prove it defers to the skill."""
    text, _ = _load_agent(name)
    assert "writing-rust" in text, (
        f"{name}.md: body must mention 'writing-rust' to prove skill deference"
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
    desc = data.get("description", "")
    assert desc, f"{name}.toml: 'description' must be non-empty"


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_developer_instructions_nonempty_and_defers(name: str) -> None:
    data = _load_agent_toml(name)
    instructions = data.get("developer_instructions", "")
    assert instructions, f"{name}.toml: 'developer_instructions' must be non-empty"
    assert "writing-rust" in str(instructions), (
        f"{name}.toml: 'developer_instructions' must mention 'writing-rust' "
        "to defer to the skill"
    )


def test_codex_toml_reviewer_sandbox_mode() -> None:
    data = _load_agent_toml("rust-reviewer")
    assert data.get("sandbox_mode") == "read-only", (
        "rust-reviewer.toml: 'sandbox_mode' must be 'read-only', "
        f"got {data.get('sandbox_mode')!r}"
    )


def test_codex_toml_implementer_no_sandbox_mode() -> None:
    data = _load_agent_toml("rust-implementer")
    assert "sandbox_mode" not in data, (
        "rust-implementer.toml must not set 'sandbox_mode' — it needs write access"
    )


# ---------------------------------------------------------------------------
# Model specification — both hosts pin the mid tier, in each one's own spelling.
# Claude .md agents use the tier alias 'model: sonnet'; Codex .toml agents use
# the slug 'gpt-5.6-terra' plus an explicit reasoning effort. Without the Codex
# pin, a spawned agent inherits the session flagship; without the effort pin,
# it drops to Terra's 'medium' default.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", _AGENT_NAMES)
def test_codex_toml_pins_both_tier_and_reasoning_effort(name: str) -> None:
    data = _load_agent_toml(name)
    assert data.get("model_reasoning_effort") == "high", (
        f"{name}.toml: 'model_reasoning_effort' must be 'high', "
        f"got {data.get('model_reasoning_effort')!r}"
    )
    assert data.get("model") == CODEX_MODEL, (
        f"{name}.toml must pin 'model' to {CODEX_MODEL!r} — otherwise Codex "
        f"falls through to the session flagship; got {data.get('model')!r}"
    )


# ---------------------------------------------------------------------------
# Reviewer punchlist contract — exact wording, both formats
# ---------------------------------------------------------------------------


def _agent_md_body(name: str) -> str:
    text = (AGENTS_DIR / f"{name}.md").read_text()
    lines = text.splitlines()
    close_idx = next(
        i for i, ln in enumerate(lines[1:], start=1) if ln.strip() == "---"
    )
    return "\n".join(lines[close_idx + 1 :])


def _agent_toml_instructions(name: str) -> str:
    return str(_load_agent_toml(name).get("developer_instructions", ""))


@pytest.mark.parametrize("kind", ["md", "toml"])
def test_reviewer_no_findings_sentinel_is_exact(kind: str) -> None:
    text = (
        _agent_md_body("rust-reviewer")
        if kind == "md"
        else _agent_toml_instructions("rust-reviewer")
    )
    assert NO_FINDINGS_SENTINEL in text, (
        f"rust-reviewer.{kind}: must contain the exact sentinel "
        f"{NO_FINDINGS_SENTINEL!r}"
    )


@pytest.mark.parametrize("kind", ["md", "toml"])
def test_reviewer_uses_the_ordinary_rust_punchlist_contract(kind: str) -> None:
    text = " ".join(
        (
            _agent_md_body("rust-reviewer")
            if kind == "md"
            else _agent_toml_instructions("rust-reviewer")
        )
        .lower()
        .split()
    )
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


# ---------------------------------------------------------------------------
# Dispatch grant
# ---------------------------------------------------------------------------


def test_dispatch_grant_names_both_agents_and_no_others() -> None:
    """Every dispatchable-agent-shaped backtick span in the grant body is one of
    the two named agents. The `writing-rust` span in the heading names the
    plugin, not a dispatch target, so the heading line is excluded.
    """
    lines = DISPATCH_GRANT.read_text().splitlines()
    body = "\n".join(ln for ln in lines if not ln.startswith("## Subagent dispatch:"))
    spans = re.findall(r"`([^`]+)`", body)
    agent_like = {s for s in spans if re.fullmatch(r"[a-z][a-z-]*", s)}
    assert agent_like == set(_AGENT_NAMES), (
        f"dispatch grant must name exactly {set(_AGENT_NAMES)!r}, got {agent_like!r}"
    )


def test_dispatch_grant_mentions_review_policy_cap() -> None:
    text = DISPATCH_GRANT.read_text()
    assert "review-policy.json" in text
    assert "never more than" in text
