from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/writing-typescript/SKILL.md"
REFERENCES = (
    "typescript-versions.md",
    "typescript-type-system.md",
    "typescript-behavior.md",
    "typescript-async.md",
    "typescript-collections.md",
    "typescript-modules.md",
    "typescript-testing.md",
    "typescript-brownfield.md",
    "typescript-tooling.md",
    "zod-v4.md",
    "vitest.md",
    "vite.md",
)


def test_skill_routes_typescript_and_excludes_other_ownership() -> None:
    text = SKILL.read_text(encoding="utf-8")
    for extension in (".ts", ".tsx", ".mts", ".cts"):
        assert extension in text
    for boundary in ("pure JavaScript", "server-framework", "ORM", "prose-only"):
        assert boundary in text


def test_skill_states_gate_precedence_and_run_exit_contract() -> None:
    text = SKILL.read_text(encoding="utf-8")
    for phrase in (
        "nearest package",
        "lint + type-check + scoped tests",
        "build",
        "transpile",
        "hook",
        "--run",
        "trusted",
        "exit 0",
        "exit 1",
        "exit 2",
    ):
        assert phrase in text


def test_skill_requires_executable_validation_for_environment_values() -> None:
    text = SKILL.read_text(encoding="utf-8")
    assert "deployment guarantee is not a runtime guard" in text
    assert "Validate required environment values in executable startup code" in text


def test_skill_links_each_base_reference_exactly_once() -> None:
    text = SKILL.read_text(encoding="utf-8")
    for reference in REFERENCES:
        assert text.count(f"]({reference})") == 1


def test_behavior_runner_does_not_rewrite_decisions_or_embed_skill() -> None:
    runner = (SKILL.parents[2] / "tests/run_behavior_evals.py").read_text(
        encoding="utf-8"
    )
    assert "normalized_decision" not in runner
    assert "choices =" not in runner
    assert 'f"<skill>' not in runner
    assert "auth.json" not in runner
    assert "--auth-mode" in runner
    assert '"legacy-host-login"' in runner
    for flag in (
        "--sandbox",
        "read-only",
        "--ignore-user-config",
        "--ephemeral",
        "--strict-config",
    ):
        assert flag in runner
