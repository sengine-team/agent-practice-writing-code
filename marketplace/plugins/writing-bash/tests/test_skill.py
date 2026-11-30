"""Public skill discovery and completion contracts."""

from __future__ import annotations

from conftest import PLUGIN_DIR

SKILL = PLUGIN_DIR / "skills/writing-bash"


def test_skill_has_precise_language_and_completion_contract() -> None:
    text = (SKILL / "SKILL.md").read_text()
    for term in (
        "name: writing-bash",
        "Use when",
        "POSIX",
        "zsh",
        "fish",
        "interactive",
        "5.2",
        "actual",
        "set -euo pipefail",
        "sourced",
        "caller options",
        "project",
        "EditorConfig",
        "ShellCheck",
        "strict_overrides",
        "reason",
        "--classify",
        "--run",
        "--full",
        "read-only",
        "exit 2",
        "missing",
        "DONE",
        "behavioral tests",
        "Hooks",
        "never",
        "writing-posix-shell",
        "shell-conventions.sample.toml",
        "review-policy.json",
        "authorization",
    ):
        assert term in text, term
    assert "automatically install" not in text
    assert "installation grants" not in text


def test_references_are_linked_and_cover_nonobvious_failures() -> None:
    references = {
        "bash-errors.md": (
            "conditional",
            "local",
            "((i++))",
            "substitution",
            "expected",
        ),
        "bash-quoting.md": ('"$@"', "array", "NUL", "eval", "glob"),
        "bash-processes.md": ("SIGPIPE", "PIPESTATUS", "trap", "status", "chmod"),
        "bash-testing.md": ("child", "Bats", "missing", "timeout", "filesystem"),
        "bash-portability.md": ("4.4", "PATH", "GNU", "BSD", "POSIX", "actual"),
    }
    skill = (SKILL / "SKILL.md").read_text()
    for name, terms in references.items():
        assert f"]({name})" in skill
        text = (SKILL / name).read_text()
        assert len(text.split()) < 1000
        for term in terms:
            assert term.lower() in text.lower(), (name, term)
