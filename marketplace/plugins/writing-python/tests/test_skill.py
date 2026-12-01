"""Port of test-skill.bash — validate SKILL.md frontmatter, portability, and content."""

from __future__ import annotations

import re

import pytest
from conftest import PLUGIN_DIR, SKILL_DIR
from test_doc_examples import MARKED_DOCS

_SKILL_TEXT = (SKILL_DIR / "SKILL.md").read_text()
_SAMPLE_TEXT = (SKILL_DIR / "python-conventions.sample.md").read_text()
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
    """Portability: no Claude-only tool names in the body (Codex must consume it verbatim).

    ``Task``/``Read``/``Write``/``Edit``/``Skill``/``Glob`` are ordinary English words, so they
    are forbidden only with the `` tool`` suffix; ``TodoWrite``/``TodoRead``/``WebFetch``/
    ``WebSearch``/``mcp__`` are not normal English and are forbidden bare.
    """
    assert not re.search(pattern, _SKILL_TEXT), (
        f"Claude-only token found in SKILL.md: {pattern!r}"
    )


@pytest.mark.parametrize(
    "heading",
    [
        "## 1. Resolve the gate",
        "## 3. Type it right the first time",
        "## 4. Suppression policy",
    ],
)
def test_skill_section_headings_present(heading: str) -> None:
    """Guard the section headings the agents/dispatch text refer to by name.

    A future renumber that breaks those references must fail here.
    """
    assert heading in _SKILL_TEXT, f"SKILL.md missing required heading: {heading!r}"


def test_skill_scoped() -> None:
    """§2 must scope tests and reserve the full suite for integration/serial."""
    assert re.search(r"SCOPED", _SKILL_TEXT, re.IGNORECASE), (
        "§2 must say tests run SCOPED"
    )


def test_skill_serially() -> None:
    assert re.search(r"SERIALLY", _SKILL_TEXT, re.IGNORECASE), (
        "§2 must reserve the full suite (serially)"
    )


def test_skill_suppression_policy() -> None:
    assert re.search(r"rarely, ever", _SKILL_TEXT, re.IGNORECASE), (
        "missing suppression policy header 'rarely, ever'"
    )


def test_skill_typing_advanced_pointer() -> None:
    assert "python-typing-advanced.md" in _SKILL_TEXT, (
        "missing Tier-2 reference pointer"
    )


def test_skill_subagent_section_header() -> None:
    """SKILL.md must contain the subagent-dispatch section header."""
    assert "## Dispatching Python to a subagent" in _SKILL_TEXT, (
        "missing section '## Dispatching Python to a subagent'"
    )


def test_skill_subagent_section_mentions_implementer() -> None:
    """Subagent section must reference the python-implementer agent."""
    assert "python-implementer" in _SKILL_TEXT, (
        "subagent section must mention 'python-implementer'"
    )


def test_skill_subagent_section_mentions_spawn_agent() -> None:
    """Subagent section must mention spawn_agent for the Codex path."""
    assert "spawn_agent" in _SKILL_TEXT, (
        "subagent section must mention 'spawn_agent' (Codex path)"
    )


def test_skill_subagent_section_mentions_codex_agents_dir() -> None:
    """Subagent section must reference ~/.codex/agents/ (the only path Codex reads)."""
    assert "~/.codex/agents/" in _SKILL_TEXT, (
        "subagent section must mention '~/.codex/agents/' (named-agent path for Codex)"
    )


def test_skill_subagent_section_no_project_scope_claim() -> None:
    """Regression guard: an old claim said a project .codex/agents/ also works.

    Codex reads agent definitions from the personal scope only (~/.codex/agents/);
    it never scans a project directory. Guard that the stale claim is gone and the
    corrected wording is present, so the test fails if the claim comes back.
    """
    marker = "## Dispatching Python to a subagent"
    section = _SKILL_TEXT[_SKILL_TEXT.find(marker) :]
    assert "(personal) or" not in section, (
        "stale claim that Codex also reads a project's .codex/agents/ must be gone"
    )
    assert "personal scope only" in section, (
        "subagent section must say Codex reads .codex/agents/ from the personal "
        "scope only"
    )


def test_skill_subagent_section_mentions_run_the_gate() -> None:
    """Subagent section must name the present enforcement: run the gate on the output."""
    marker = "## Dispatching Python to a subagent"
    section = _SKILL_TEXT[_SKILL_TEXT.find(marker) :]
    assert "run the gate" in section, (
        "subagent section must mention 'run the gate' (the present, host-agnostic enforcement)"
    )


def test_skill_subagent_section_wires_resolve_gate_run() -> None:
    """The 'Always' enforcement must point at the runnable backstop: resolve_gate.sh --run."""
    marker = "## Dispatching Python to a subagent"
    section = _SKILL_TEXT[_SKILL_TEXT.find(marker) :]
    assert "resolve_gate.sh" in section, (
        "subagent section must name 'resolve_gate.sh' (the runnable enforcement backstop)"
    )
    assert "--run" in section, (
        "subagent section must name the '--run' mode of resolve_gate.sh"
    )


def test_skill_subagent_section_marketplace_vendors_claude() -> None:
    """Dispatch section must say the marketplace install vendors the Claude agents."""
    marker = "## Dispatching Python to a subagent"
    section = _SKILL_TEXT[_SKILL_TEXT.find(marker) :]
    assert "vendors" in section, (
        "subagent section must mention 'vendors' (marketplace install vendors Claude agents)"
    )


def test_skill_subagent_section_names_the_codex_agent_installer() -> None:
    """Dispatch section must name the installer that copies the Codex agent TOMLs.

    ``codex plugin add`` does not copy them; ``hooks/codex/install_codex_hooks.sh`` does.

    Real regression guard: the OLD stale caveat ("No installer copies them there yet") also
    contained "copies", so a bare ``"copies" in section`` would pass on a revert. Instead assert
    the stale phrasing is GONE and a distinctive substring of the NEW wording is present — the
    test must FAIL if the Codex bullet reverts to "No installer copies them there yet".
    """
    marker = "## Dispatching Python to a subagent"
    section = _SKILL_TEXT[_SKILL_TEXT.find(marker) :]
    assert "no installer" not in section.lower(), (
        "stale caveat 'No installer ... yet' must be gone from the subagent section"
    )
    assert "`hooks/codex/install_codex_hooks.sh` copies" in section, (
        "subagent section must name the installer that copies the agent TOMLs"
    )
    assert "`codex plugin add` does not" in section


def test_no_claudeism_in_subagent_section() -> None:
    """New subagent section must not introduce any forbidden '<verb> tool' token."""
    # Extract just the subagent section to give a targeted failure message.
    marker = "## Dispatching Python to a subagent"
    start = _SKILL_TEXT.find(marker)
    assert start != -1, "subagent section not found"
    section = _SKILL_TEXT[start:]
    forbidden = re.compile(
        r"\b(Task|Skill|Bash|Glob|Read|Write|Edit|WebFetch|WebSearch|Computer) tool\b"
    )
    match = forbidden.search(section)
    assert not match, (
        f"forbidden Claude-only token in subagent section: {match.group()!r}"
    )


def test_skill_silence_not_green() -> None:
    """Hooks/silence must never read as a green pass — unknown, not green, never satisfy DONE."""
    assert re.search(r"unknown|not green|never satisfy", _SKILL_TEXT, re.I), (
        "SKILL.md must say hook silence/exit-2 is unknown/not green, or hooks never satisfy DONE"
    )


def test_skill_config_as_spec() -> None:
    """Project settings win; skill must not invent a second policy."""
    assert re.search(r"project.*(gate|settings)|config-as-spec", _SKILL_TEXT, re.I), (
        "SKILL.md must state config-as-spec / project gate or settings win"
    )


def test_skill_run_not_sole_done() -> None:
    """--run is a backstop; DONE still needs project gate language (scoped/project)."""
    # must not claim --run alone is full DONE without project gate language nearby
    assert "scoped" in _SKILL_TEXT.lower() or "project" in _SKILL_TEXT.lower()
    assert re.search(
        r"backstop|not (sufficient|DONE)|alone is not DONE",
        _SKILL_TEXT,
        re.I,
    ), "--run must be demoted to backstop / not sole DONE"


def test_skill_hooks_opt_in_marker() -> None:
    """Opt-in local marker path and refuse-if-tracked must be documented."""
    assert ".claude/writing-python-gate.local" in _SKILL_TEXT, (
        "SKILL.md must name the opt-in marker .claude/writing-python-gate.local"
    )
    assert re.search(r"refuse|tracked", _SKILL_TEXT, re.I), (
        "SKILL.md must say refuse if the opt-in marker is tracked"
    )
    assert re.search(r"advisory|PostToolUse|style-autofix|format", _SKILL_TEXT, re.I), (
        "SKILL.md must describe hooks as PostToolUse / style-autofix / advisory"
    )


def test_skill_documents_plugin_owned_codex_hooks() -> None:
    """Codex uses the plugin hook manifest, not a manually installed config block."""
    assert "plugin-owned" in _SKILL_TEXT
    assert "hooks/codex/hooks.json" in _SKILL_TEXT
    assert "systemMessage" in _SKILL_TEXT
    assert re.search(r"UI|event-stream", _SKILL_TEXT, re.I)
    assert re.search(r"not model-visible", _SKILL_TEXT, re.I)
    assert not re.search(
        r"install(?: the)? managed block.*install_codex_hooks\.sh.*into",
        _SKILL_TEXT,
        re.I | re.S,
    )


@pytest.mark.parametrize("text", [_SKILL_TEXT, _SAMPLE_TEXT])
def test_codex_hook_changes_require_fresh_session_and_approval(text: str) -> None:
    assert "fresh session" in text
    assert "approve changed plugin hook definitions in `/hooks`" in text


def test_skill_documents_cross_host_python_touch_guard() -> None:
    """Every host must keep Stop silent until this session touched Python."""
    if not _HAS_ARCHITECTURE:
        pytest.skip("architecture doc not present in filtered product seed")
    assert re.search(r"same (host|host,).*repo.*session", _SKILL_TEXT, re.I | re.S)
    assert re.search(r"existing .*\.py|existing Python", _SKILL_TEXT, re.I)
    assert re.search(r"one[- ]shot", _SKILL_TEXT, re.I)
    assert re.search(r"Bash[- ]only.*silent", _SKILL_TEXT, re.I | re.S)
    assert re.search(r"Claude.*Grok", _SKILL_TEXT, re.I | re.S)


@pytest.mark.parametrize(
    "text",
    [_SKILL_TEXT, _SAMPLE_TEXT] + ([_ARCHITECTURE_TEXT] if _HAS_ARCHITECTURE else []),
)
def test_python_touch_ledger_is_distinct_from_persistent_opt_in(text: str) -> None:
    assert "opt-in marker is persistent" in text
    assert "Python-touch ledger entry is one-shot" in text
    assert "marker is one-shot" not in text


def test_architecture_documents_built_cross_host_stop_contract() -> None:
    if not _HAS_ARCHITECTURE:
        pytest.skip("architecture doc not present in filtered product seed")
    assert "decision is recorded, not built" not in _ARCHITECTURE_TEXT
    assert "built one-shot cross-host Stop trigger" in _ARCHITECTURE_TEXT


def test_architecture_qualifies_stop_command_ownership() -> None:
    if not _HAS_ARCHITECTURE:
        pytest.skip("architecture doc not present in filtered product seed")
    assert (
        "Stop itself adds no path arguments and inserts no `uv sync`"
        in _ARCHITECTURE_TEXT
    )
    assert "recognized `uv run <checker>` recipe" in _ARCHITECTURE_TEXT
    assert "repo `.venv` contains that executable" in _ARCHITECTURE_TEXT
    assert (
        "recognized bare checker may run from `PATH` or the repo `.venv`"
        in _ARCHITECTURE_TEXT
    )
    assert "Makefile and unknown recipes are project-owned" in _ARCHITECTURE_TEXT
    assert "may sync, fetch, or install" in _ARCHITECTURE_TEXT
    assert (
        "It never adds path arguments, runs `uv sync`, or fetches a checker"
        not in _ARCHITECTURE_TEXT
    )
    assert "with no extra path args and no `uv sync`" not in _ARCHITECTURE_TEXT


def test_skill_qualifies_stop_command_ownership() -> None:
    assert "Stop adds no path arguments and inserts no `uv sync`" in _SKILL_TEXT
    assert re.search(r"recognized `uv run <checker>`\s+recipe", _SKILL_TEXT)
    assert re.search(r"Makefile and unknown recipes are\s+project-owned", _SKILL_TEXT)
    assert "may sync, fetch, or install" in _SKILL_TEXT
    assert "as-is (no path args, no `uv sync`)" not in _SKILL_TEXT


@pytest.mark.parametrize(
    "name",
    [
        "python-typing-advanced.md",
        "python-behavior.md",
        "python-testing.md",
        "python-brownfield.md",
        "python-fastapi.md",
        "python-cli.md",
        "python-contracts.md",
        "python-premortem.md",
        "python-astral.md",
        "python-versions.md",
        "python-iteration.md",
        "python-datastructures.md",
        "python-idioms.md",
    ],
)
def test_architecture_lists_every_shipped_lazy_reference(name: str) -> None:
    if not _HAS_ARCHITECTURE:
        pytest.skip("architecture doc not present in filtered product seed")
    phase_d = _ARCHITECTURE_TEXT.split("**Phase D lazy craft refs (shipped).**", 1)[1]
    phase_d = phase_d.split("### Portability is a hard constraint", 1)[0]
    assert name in phase_d
    assert "not shipped yet" not in phase_d


def test_architecture_names_current_hook_tests() -> None:
    if not _HAS_ARCHITECTURE:
        pytest.skip("architecture doc not present in filtered product seed")
    for name in (
        "test_hooks_codex_adapter.py",
        "test_hooks_grok_adapter.py",
        "test_hooks_coarse_typecheck.py",
    ):
        assert name in _ARCHITECTURE_TEXT
    assert "test_hooks_codex.py" not in _ARCHITECTURE_TEXT
    assert "test_hooks_grok.py" not in _ARCHITECTURE_TEXT


@pytest.mark.parametrize(
    "path",
    [
        "hooks/hooks.json",
        "hooks/codex/hooks.json",
        "hooks/grok/writing-python-gate.json",
        "hooks/common/coarse_typecheck.sh",
        "hooks/common/codex_post_edit.sh",
        "hooks/common/codex_coarse_typecheck.sh",
        "hooks/common/grok_post_edit.sh",
        "hooks/common/grok_coarse_typecheck.sh",
        "hooks/common/python_touch_ledger.py",
        "hooks/codex/install_codex_hooks.sh",
        "hooks/grok/install_grok_hooks.sh",
        "scripts/tests/test_install_runtime.py",
        "scripts/tests/test_validate_marketplace.py",
    ],
)
def test_architecture_evidence_lists_current_hook_surfaces(path: str) -> None:
    if not _HAS_ARCHITECTURE:
        pytest.skip("architecture doc not present in filtered product seed")
    evidence = _ARCHITECTURE_TEXT.split("## Evidence", 1)[1]
    assert path in evidence


def test_architecture_frames_current_hooks_as_cross_host() -> None:
    if not _HAS_ARCHITECTURE:
        pytest.skip("architecture doc not present in filtered product seed")
    assert "## Cross-host advisory hooks (shipped)" in _ARCHITECTURE_TEXT
    assert "## Claude PostToolUse hooks (Phase A shipped)" not in _ARCHITECTURE_TEXT
    assert "Claude, Codex, and Grok" in _ARCHITECTURE_TEXT


def test_architecture_keeps_detailed_codex_runbook_in_readme() -> None:
    if not _HAS_ARCHITECTURE:
        pytest.skip("architecture doc not present in filtered product seed")
    runbook = _ARCHITECTURE_TEXT.split("## The Codex discovery runbook", 1)[1]
    runbook = runbook.split("## Adding another language", 1)[0]
    assert "detailed install, discovery, and smoke runbook" in runbook
    assert "`SKILL.md` carries the hook lifecycle essentials" in runbook
    assert "deliberately not `SKILL.md`" not in runbook
    assert "Not even a one-line pointer" not in runbook


# ---------------------------------------------------------------------------
# Behavior (judgment) — capped body bullets + lazy python-behavior.md
# ---------------------------------------------------------------------------

_BEHAVIOR_PHRASES = (
    "silent swallow",
    "import-time",
    "mutable default",
    "Literal",
    "keyword-only",
    "O(1)",
)


@pytest.mark.parametrize("phrase", _BEHAVIOR_PHRASES)
def test_skill_behavior_bullet_phrase(phrase: str) -> None:
    """SKILL.md body must name each capped behavior rule (short phrase)."""
    assert phrase in _SKILL_TEXT, f"SKILL.md missing behavior bullet phrase {phrase!r}"


def test_skill_behavior_pointer() -> None:
    """SKILL.md must point depth examples at the lazy python-behavior.md doc."""
    assert "python-behavior.md" in _SKILL_TEXT, (
        "SKILL.md must point to python-behavior.md for behavior depth"
    )


def test_python_behavior_exists() -> None:
    """Lazy depth doc must live next to SKILL.md."""
    path = SKILL_DIR / "python-behavior.md"
    assert path.is_file(), f"missing lazy behavior doc: {path}"


def test_python_behavior_has_enough_python_blocks() -> None:
    """python-behavior.md needs ≥6 ```python blocks (good/bad per capped bullet)."""
    path = SKILL_DIR / "python-behavior.md"
    text = path.read_text()
    blocks = re.findall(r"```python\n", text)
    assert len(blocks) >= 6, (
        f"python-behavior.md must have ≥6 ```python blocks, found {len(blocks)}"
    )


# ---------------------------------------------------------------------------
# Testing craft — lazy python-testing.md
# ---------------------------------------------------------------------------


def test_skill_testing_pointer() -> None:
    """SKILL.md must point test craft at the lazy python-testing.md doc."""
    assert "python-testing.md" in _SKILL_TEXT, (
        "SKILL.md must point to python-testing.md when writing/changing tests"
    )


def test_python_testing_exists() -> None:
    """Lazy testing doc must live next to SKILL.md."""
    path = SKILL_DIR / "python-testing.md"
    assert path.is_file(), f"missing lazy testing doc: {path}"


# ---------------------------------------------------------------------------
# Brownfield — lazy python-brownfield.md
# ---------------------------------------------------------------------------


def test_skill_brownfield_pointer() -> None:
    """SKILL.md must point gradual / legacy adoption at python-brownfield.md."""
    assert "python-brownfield.md" in _SKILL_TEXT, (
        "SKILL.md must point to python-brownfield.md for brownfield / partial-strict"
    )


def test_python_brownfield_exists() -> None:
    """Lazy brownfield doc must live next to SKILL.md."""
    path = SKILL_DIR / "python-brownfield.md"
    assert path.is_file(), f"missing lazy brownfield doc: {path}"


@pytest.mark.parametrize(
    "topic",
    [
        "ANN",
        "gradual",
        "whole-tree",
        "known-first-party",
        "writing-python-gate.local",
        "config-as-spec",
    ],
)
def test_python_brownfield_covers_topic(topic: str) -> None:
    """python-brownfield.md must name each Task 16 coverage topic."""
    text = (SKILL_DIR / "python-brownfield.md").read_text()
    assert topic in text, f"python-brownfield.md missing topic {topic!r}"


# ---------------------------------------------------------------------------
# FastAPI craft — lazy python-fastapi.md (Task 19)
# ---------------------------------------------------------------------------


def test_skill_fastapi_pointer() -> None:
    """SKILL.md must point FastAPI work at the lazy python-fastapi.md doc only."""
    assert "python-fastapi.md" in _SKILL_TEXT, (
        "SKILL.md must point to python-fastapi.md when FastAPI is in play"
    )


def test_python_fastapi_exists() -> None:
    """Lazy FastAPI craft doc must live next to SKILL.md."""
    path = SKILL_DIR / "python-fastapi.md"
    assert path.is_file(), f"missing lazy FastAPI doc: {path}"


@pytest.mark.parametrize(
    "phrase",
    [
        "Hard non-goals",
        "scaffold",
        "auth",
        "ORM",
        "Depends",
        "B008",
        "lifespan",
        "response_model",
        "async",
    ],
)
def test_python_fastapi_covers_phrase(phrase: str) -> None:
    """python-fastapi.md must state non-goals and core FastAPI craft topics."""
    text = (SKILL_DIR / "python-fastapi.md").read_text()
    assert phrase in text, f"python-fastapi.md missing phrase {phrase!r}"


def test_python_fastapi_hard_non_goals_section() -> None:
    """Hard non-goals must explicitly rule out app scaffold, auth product, and ORM."""
    text = (SKILL_DIR / "python-fastapi.md").read_text()
    # Section title + the three Task-19 non-goals (wording may vary slightly).
    assert re.search(r"hard non-goals", text, re.I), (
        "python-fastapi.md must have a Hard non-goals section"
    )
    assert re.search(r"scaffold", text, re.I), "non-goals must mention no app scaffold"
    assert re.search(r"auth", text, re.I), "non-goals must mention no auth product"
    assert re.search(r"\bORM\b", text), "non-goals must mention no ORM"


# ---------------------------------------------------------------------------
# CLI craft — lazy python-cli.md (Task 20)
# ---------------------------------------------------------------------------


def test_skill_cli_pointer() -> None:
    """SKILL.md must point CLI work at the lazy python-cli.md doc only."""
    assert "python-cli.md" in _SKILL_TEXT, (
        "SKILL.md must point to python-cli.md when argparse/Click/Typer CLI is in play"
    )


def test_python_cli_exists() -> None:
    """Lazy CLI craft doc must live next to SKILL.md."""
    path = SKILL_DIR / "python-cli.md"
    assert path.is_file(), f"missing lazy CLI doc: {path}"


@pytest.mark.parametrize(
    "phrase",
    [
        "Hard non-goals",
        "exit",
        "argparse",
        "Click",
        "Typer",
        "import-time",
        "stdout",
        "logging",
        "B008",
    ],
)
def test_python_cli_covers_phrase(phrase: str) -> None:
    """python-cli.md must state non-goals and core CLI craft topics."""
    text = (SKILL_DIR / "python-cli.md").read_text()
    assert phrase in text, f"python-cli.md missing phrase {phrase!r}"


def test_python_cli_hard_non_goals_section() -> None:
    """Hard non-goals must rule out full app framework product and packaging product guide."""
    text = (SKILL_DIR / "python-cli.md").read_text()
    assert re.search(r"hard non-goals", text, re.I), (
        "python-cli.md must have a Hard non-goals section"
    )
    assert re.search(r"craft only", text, re.I), "non-goals must say craft only"
    assert re.search(r"app framework|framework product", text, re.I), (
        "non-goals must rule out a full app framework product"
    )
    assert re.search(r"packag", text, re.I), (
        "non-goals must rule out a packaging product guide"
    )


# ---------------------------------------------------------------------------
# Sibling lazy refs - contracts, pre-mortem, astral (Tasks 22-23)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "python-contracts.md",
        "python-premortem.md",
        "python-astral.md",
    ],
)
def test_skill_sibling_lazy_pointer(name: str) -> None:
    assert name in _SKILL_TEXT, f"SKILL.md must point to {name}"


@pytest.mark.parametrize(
    "name",
    [
        "python-contracts.md",
        "python-premortem.md",
        "python-astral.md",
    ],
)
def test_sibling_lazy_doc_exists(name: str) -> None:
    path = SKILL_DIR / name
    assert path.is_file(), f"missing {path}"


def test_python_contracts_non_goals() -> None:
    text = (SKILL_DIR / "python-contracts.md").read_text()
    assert re.search(r"hard non-goals", text, re.I)
    assert "Precondition" in text or "precondition" in text


def test_python_premortem_five_questions() -> None:
    text = (SKILL_DIR / "python-premortem.md").read_text()
    assert re.search(r"hard non-goals", text, re.I)
    assert "roll back" in text.lower() or "rollback" in text.lower()


def test_python_astral_not_second_gate() -> None:
    text = (SKILL_DIR / "python-astral.md").read_text()
    assert "docs.astral.sh" in text
    assert re.search(r"not a second gate|second gate", text, re.I)


@pytest.mark.parametrize(
    "name",
    [
        "python-versions.md",
        "python-iteration.md",
        "python-datastructures.md",
        "python-idioms.md",
    ],
)
def test_skill_points_at_every_new_reference(name: str) -> None:
    """Each new reference doc must be reachable, or it is never read."""
    assert name in _SKILL_TEXT, f"SKILL.md must point to {name}"


def test_every_marked_doc_exists() -> None:
    """A typo in a filename must fail, not silently ship an ungated document.

    The harness filters MARKED_DOCS to files that exist, so a misnamed document
    would be skipped forever rather than checked. This is the assertion that
    makes the harness's coverage real.
    """
    missing = [name for name in MARKED_DOCS if not (SKILL_DIR / name).is_file()]
    assert not missing, f"declared in MARKED_DOCS but absent from disk: {missing}"


def test_skill_tells_the_reader_to_check_requires_python() -> None:
    """Without this line the version table is never opened."""
    assert "requires-python" in _SKILL_TEXT, (
        "SKILL.md must tell the reader to check requires-python before writing "
        "version-sensitive syntax"
    )
