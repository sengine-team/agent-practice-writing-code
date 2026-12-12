"""Validate SKILL.md frontmatter, gate contract, project-rules section and routing."""

from __future__ import annotations

import re
from typing import Final

import pytest
from conftest import SKILL_DIR
from cpp_doc_markers import parse_document
from spec_support import SPEC_ABSENT_REASON, SPEC_PATH, spec_table_cells

_SKILL_PATH: Final = SKILL_DIR / "SKILL.md"
_SKILL_TEXT: Final = (
    _SKILL_PATH.read_text(encoding="utf-8") if _SKILL_PATH.is_file() else ""
)
_OVERRIDE_HEADING: Final = "## When project rules override these standards"
# The Claude skill loader caps a description at 1024 characters.
_DESCRIPTION_LIMIT: Final = 1024

ELEVEN_DOCUMENTS: Final = (
    "cpp-versions.md",
    "cpp-errors.md",
    "cpp-concurrency.md",
    "cpp-antipatterns.md",
    "cpp-testing.md",
    "cpp-interop.md",
    "cpp-serialization.md",
    "cpp-cli.md",
    "cpp-services.md",
    "cpp-api.md",
    "cpp-build.md",
)


def _frontmatter() -> str:
    parts = _SKILL_TEXT.split("---", 2)
    assert len(parts) == 3, "SKILL.md must open with a --- frontmatter block"
    return parts[1]


def _description() -> str:
    """The folded `description: >` value as one line of text."""
    lines = _frontmatter().splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line.startswith("description:")), None
    )
    assert start is not None, "frontmatter must carry a description"
    first = lines[start].removeprefix("description:").strip()
    body = [] if first in {">", "|", ">-", "|-"} else [first]
    for line in lines[start + 1 :]:
        if line and not line.startswith(" "):
            break
        body.append(line.strip())
    return " ".join(part for part in body if part)


def _section(heading: str) -> str:
    """Text from *heading* up to the next level-two heading."""
    assert heading in _SKILL_TEXT, f"SKILL.md missing heading: {heading!r}"
    rest = _SKILL_TEXT.split(heading, 1)[1]
    following = re.search(r"^## ", rest, re.MULTILINE)
    return rest if following is None else rest[: following.start()]


def _gate_section() -> str:
    """Section 1 with its level-three subsections."""
    rest = _SKILL_TEXT.split("## 1. Resolve the gate", 1)
    assert len(rest) == 2, "SKILL.md missing the gate section"
    return rest[1].split("## 2. Run it, tiered", 1)[0]


def test_skill_frontmatter_opens() -> None:
    assert _SKILL_TEXT.splitlines()[:1] == ["---"], (
        "SKILL.md must start with --- frontmatter"
    )


def test_skill_frontmatter_name() -> None:
    assert re.search(r"^name: writing-cpp$", _frontmatter(), re.MULTILINE), (
        "frontmatter must contain 'name: writing-cpp'"
    )


def test_skill_description_starts_with_use_when() -> None:
    description = _description()
    assert description.startswith("Use when"), description
    assert len(description) <= _DESCRIPTION_LIMIT, len(description)


def test_skill_description_has_positive_and_negative() -> None:
    description = _description()
    assert "Positive:" in description, "description must carry a Positive clause"
    assert "Negative:" in description, "description must carry a Negative clause"
    assert description.index("Positive:") < description.index("Negative:")
    for trigger in (
        "clang-tidy",
        "sanitizer",
        "CMake",
        "ctest",
        "pure C",
        "writing-docs",
    ):
        assert trigger in description, f"description must name {trigger!r}"


@pytest.mark.parametrize("name", ELEVEN_DOCUMENTS)
def test_every_one_of_the_eleven_documents_exists_and_is_routed(name: str) -> None:
    assert (SKILL_DIR / name).is_file(), f"{name} is not shipped"
    routing = _section("## Which reference document covers what")
    assert re.search(rf"→ `{re.escape(name)}`", routing), (
        f"{name} has no '(topic → {name})' routing line"
    )


def test_every_shipped_document_is_routed_from_the_skill() -> None:
    for doc in sorted(SKILL_DIR.glob("cpp-*.md")):
        if doc.name.endswith(".sample.md"):
            continue
        assert doc.name in _SKILL_TEXT, f"{doc.name} is shipped but never routed to"


_ROUTING_DOC_PATTERN: Final = re.compile(r"(?<![\w./])cpp-[\w-]*\.md")
_NOT_SHIPPED_MARKER: Final = "not shipped yet"


def test_every_routed_document_exists_unless_marked_not_shipped() -> None:
    for line in _SKILL_TEXT.splitlines():
        for match in _ROUTING_DOC_PATTERN.finditer(line):
            name = match.group(0)
            if (SKILL_DIR / name).is_file():
                continue
            assert _NOT_SHIPPED_MARKER in line.lower(), (
                f"{name} is routed to but does not exist, and the line is not marked "
                f"{_NOT_SHIPPED_MARKER!r}: {line!r}"
            )


@pytest.mark.parametrize("name", ["cpp-embedded.md", "cpp-brownfield.md"])
def test_unwritten_documents_are_named_as_not_shipped(name: str) -> None:
    lines = [line for line in _SKILL_TEXT.splitlines() if name in line]
    assert lines, f"SKILL.md must name {name}"
    assert all(_NOT_SHIPPED_MARKER in line.lower() for line in lines)


@pytest.mark.parametrize(
    "heading",
    [
        "## 1. Resolve the gate",
        "### Hooks (opt-in)",
        "### Strict configuration shipped with the skill",
        "## 2. Run it, tiered",
        "## 3. Get ownership and lifetime right the first time",
        "## 4. Suppression policy",
        "## Behavior (judgment)",
        "## 5. Discipline",
        "## 6. Project deltas",
        _OVERRIDE_HEADING,
        "## Which reference document covers what",
        "## Lightweight review after the gate",
        "## Dispatching C++ to a subagent",
    ],
)
def test_required_section_headings_present(heading: str) -> None:
    assert heading in _SKILL_TEXT, f"SKILL.md missing required heading: {heading!r}"


def test_gate_section_runs_ctest_with_no_tests_error() -> None:
    assert "--no-tests=error" in _gate_section()


def test_gate_section_names_the_four_gate_commands() -> None:
    gate = _gate_section()
    for command in (
        "clang-format --dry-run -Werror",
        "cmake --build --preset gate",
        "run-clang-tidy -p",
        "ctest --preset gate --no-tests=error",
    ):
        assert command in gate, f"gate section must quote {command!r}"


def test_gate_section_defines_done_and_the_backstop() -> None:
    gate = _SKILL_TEXT.split("## 1. Resolve the gate", 1)[0] + _gate_section()
    assert "DONE" in gate
    assert "resolve_gate.sh --run" in gate
    assert "resolve_gate.sh --full" in gate
    assert re.search(r"not sufficient[^.]*DONE", gate), (
        "must say --run is not sufficient for DONE when the project gate differs"
    )
    assert re.search(r"never satisfy DONE", gate), "hooks never satisfy DONE"


def test_gate_section_names_roles_and_config_line() -> None:
    gate = _gate_section()
    for role in ("`format`", "`lint`", "`test`"):
        assert role in gate, f"gate section must name the {role} role"
    assert (
        "config: gate=<source> tidy=<files|shipped> format=<path|none> "
        "std=<NN|mixed|unset> exceptions=<allowed|forbidden|unknown> overrides=<n>"
    ) in _SKILL_TEXT
    for marker in ("candidate:", "ask:", "note: weak-gate:"):
        assert marker in _SKILL_TEXT, f"SKILL.md must name the {marker!r} line"


def test_werror_appears_only_in_a_quoted_gate_command_or_a_prohibition() -> None:
    lines = [line for line in _SKILL_TEXT.splitlines() if "-Werror" in line]
    assert lines, "the format gate command must be quoted"
    for line in lines:
        quoted = "clang-format --dry-run -Werror" in line
        prohibition = re.search(r"\b(never|not)\b", line, re.IGNORECASE)
        assert quoted or prohibition, f"stray -Werror advice: {line!r}"


@pytest.mark.parametrize("token", ["CMAKE_CXX_CLANG_TIDY", "abort_on_error"])
def test_dangerous_settings_appear_only_as_prohibitions(token: str) -> None:
    for line in _SKILL_TEXT.splitlines():
        if token in line:
            assert re.search(r"\b(never|not)\b", line, re.IGNORECASE), line


def test_skill_has_a_project_rules_win_section() -> None:
    section = _section(_OVERRIDE_HEADING)
    for needle in (
        "`.clang-tidy`",
        "`.clang-format`",
        "declared standard",
        "[[overrides]]",
        "--config-file",
        "WarningsAsErrors",
        "`key`",
        "`scope`",
        "`reason`",
        "configure_preset",
        "build_preset",
        "test_preset",
        "--changed-since",
        "std=mixed",
        "exceptions=forbidden",
    ):
        assert needle in section, f"project-rules section must name {needle!r}"
    assert re.search(r"agent[^.]*never writes", section), (
        "must say the agent never writes the overrides table"
    )
    assert re.search(r"byte-identical", section), "shipped copy reports as shipped"


def test_override_table_rows_appear_in_the_skill() -> None:
    if not SPEC_PATH.is_file():
        pytest.skip(SPEC_ABSENT_REASON)
    cells = spec_table_cells()
    assert len(cells) == 14, cells
    section = _section(_OVERRIDE_HEADING)
    for cell in cells:
        assert cell in section, f"override table cell missing from SKILL.md: {cell!r}"


def test_skill_says_a_two_compiler_project_runs_the_second_in_ci() -> None:
    assert re.search(
        r"one pinned compiler[^.]*\.[^.]*(both GCC and Clang|GCC and Clang)[^.]*"
        r"second[^.]*\bCI\b",
        _SKILL_TEXT,
    ), "SKILL.md must say a project supporting GCC and Clang runs the second in CI"


def test_behavior_section_qualifies_error_code() -> None:
    section = _section("## Behavior (judgment)")
    for needle in (
        "bugprone-unused-return-value",
        "std::error_code",
        "std::expected",
        "custom enum",
        "`throw e;`",
        "catch (...)",
        "`*e`",
        "predicate",
        "static_cast",
    ):
        assert needle in section, f"Behavior section must name {needle!r}"


def test_new_project_floor_and_declared_standard() -> None:
    assert re.search(r"C\+\+20 floor[^.]*new project", _SKILL_TEXT)
    assert re.search(r"declared[^.]*standard[^.]*wins|lower standard wins", _SKILL_TEXT)
    assert "cpp-versions.md" in _SKILL_TEXT


@pytest.mark.parametrize(
    "trap_fragment",
    [
        "Owning raw `new` and `delete`",
        "`shared_ptr` by reflex",
        "Dangling `string_view`, `span`",
        "Use after move",
        "Special members and slicing",
        "Iterator and reference invalidation",
        "`auto` copies where `const auto&` was meant",
        "Lambda captures that outlive their scope",
    ],
)
def test_eight_ownership_traps_present(trap_fragment: str) -> None:
    section = _section("## 3. Get ownership and lifetime right the first time")
    assert trap_fragment in section, f"missing ownership trap: {trap_fragment!r}"


def test_traps_and_suppression_rules_are_numbered() -> None:
    traps = _section("## 3. Get ownership and lifetime right the first time")
    for n in range(1, 9):
        assert re.search(rf"^{n}\. ", traps, re.MULTILINE), f"trap {n} not numbered"
    rules = _section("## 4. Suppression policy")
    for n in range(1, 6):
        assert re.search(rf"^{n}\. ", rules, re.MULTILINE), f"rule {n} not numbered"
    for needle in (
        "check_suppressions.sh",
        "// INVARIANT:",
        "bugprone-empty-catch",
        "-Wno-",
        "#pragma",
        "NOLINT(check-name): reason",
    ):
        assert needle in rules, f"suppression section must name {needle!r}"


def test_tiers_name_the_sanitizer_rules() -> None:
    tiers = _section("## 2. Run it, tiered")
    for needle in ("-fno-sanitize-recover=undefined", "asan-ubsan-o0", "tsan", "MIRI"):
        assert needle in tiers, f"tier section must name {needle!r}"


def test_skill_names_hooks_opt_in_marker() -> None:
    hooks = _section("## 1. Resolve the gate") + _gate_section()
    assert ".claude/writing-cpp-gate.local" in hooks
    assert "clang-format -i --fallback-style=none" in hooks
    assert re.search(r"refuse|tracked", hooks, re.IGNORECASE)
    assert "~/.grok/hooks/writing-cpp-gate.json" in hooks


def test_skill_names_the_shipped_files() -> None:
    for name in (
        "strict-tidy.yaml",
        "strict-warnings.cmake",
        "strict-presets.json",
        "strict-ast.query",
        "cpp_ast.py",
        "example.clang-format",
        "check_suppressions.sh",
        "-Wlifetime-safety-all",
        "openmp-exception-escape",
        "bugprone-unsafe-functions",
    ):
        assert name in _SKILL_TEXT, f"SKILL.md must name {name}"


def test_review_section_points_at_review_policy() -> None:
    assert "../../review-policy.json" in _section(
        "## Lightweight review after the gate"
    )


def test_subagent_section() -> None:
    section = _SKILL_TEXT[_SKILL_TEXT.find("## Dispatching C++ to a subagent") :]
    for needle in (
        "cpp-implementer",
        "cpp-reviewer",
        "spawn_agent",
        "~/.codex/agents/",
        "personal scope only",
        "resolve_gate.sh --run",
    ):
        assert needle in section, f"subagent section must name {needle!r}"
    assert "(personal) or" not in section


def test_skill_has_no_sibling_repo_name_or_first_person() -> None:
    # Joined at run time: the repository-boundaries test allowlists every literal mention
    # of the sibling repo, and this assertion is not a citation of it.
    sibling_repo = "-".join(("shared", "devtools"))
    assert sibling_repo not in _SKILL_TEXT
    prose = re.sub(r"`[^`]*`", "", _SKILL_TEXT)
    assert not re.search(r"\b(I|we|We|our|Our|us)\b", prose), "no first person"


def test_every_cpp_block_parses_under_the_marker_grammar() -> None:
    """parse_document raises on a block with a missing or malformed marker."""
    for example in parse_document(_SKILL_PATH):
        assert example.kind in {"good", "bad-gate", "bad-behavior", "illustrative"}
