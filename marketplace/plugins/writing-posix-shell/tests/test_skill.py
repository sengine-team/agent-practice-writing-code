"""Discovery, reference routing, and project configuration contracts."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from conftest import PLUGIN_DIR
from shell_support import load_config

if TYPE_CHECKING:
    from pathlib import Path

SKILL = PLUGIN_DIR / "skills/writing-posix-shell"


def test_discovery_routes_the_language_and_excludes_other_work() -> None:
    text = (SKILL / "SKILL.md").read_text()
    description = text.split("description: ", 1)[1].splitlines()[0]
    assert description.startswith("Use when")
    for trigger in ("POSIX", "/bin/sh", "portability", "shell"):
        assert trigger in description
    for boundary in ("writing-bash", "zsh", "fish", "interactive"):
        assert boundary in text
    for contract in (
        "POSIX.1-2017",
        "POSIX.1-2024",
        "#!/bin/sh",
        "set -eu",
        "caller options",
        "dash",
        "busybox-ash",
        "supplementary",
        "ShellSpec",
        "EditorConfig",
        "ShellCheck",
        "--classify",
        "--run",
        "--full",
        "read-only",
        "exit 2",
        "DONE",
        "behavioral tests",
        "Hooks",
        "review-policy.json",
        "authorization",
        "shell-conventions.sample.toml",
    ):
        assert contract in text, contract
    assert len(text.split()) < 750


def test_focused_references_cover_the_runtime_failure_contract() -> None:
    contracts = {
        "posix-errors.md": (
            "conditional",
            "substitution",
            "local",
            "expected",
            "pipeline",
            "$?",
        ),
        "posix-quoting.md": (
            '"$@"',
            "set --",
            "IFS= read -r",
            "case",
            "eval",
            "redirection",
        ),
        "posix-processes.md": ("SIGPIPE", "trap", "status", "chmod", "signal", "cd"),
        "posix-portability.md": (
            "2017",
            "2024",
            "pipefail",
            "GNU",
            "BSD",
            "read -d",
            "xargs -0",
            "find",
        ),
        "posix-testing.md": (
            "--shell",
            "child",
            "Bats",
            "timeout",
            "filesystem",
            "incomplete",
            "0.11",
        ),
    }
    text = (SKILL / "SKILL.md").read_text()
    for filename, terms in contracts.items():
        assert f"]({filename})" in text
        reference = (SKILL / filename).read_text()
        assert len(reference.split()) < 1200
        for term in terms:
            assert term in reference, (filename, term)


def test_documented_configuration_uses_the_actual_schema(tmp_path: Path) -> None:
    text = (SKILL / "posix-testing.md").read_text()
    snippets = re.findall(r"```toml\n(.*?)```", text, re.DOTALL)
    assert len(snippets) == 1
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/.nobackup").touch()
    (tmp_path / "scripts/legacy.sh").write_text("#!/bin/sh\nset -u\n")
    (tmp_path / "shell-conventions.toml").write_text(snippets[0])
    config = load_config(tmp_path)
    assert config.posix_standard == "2017"
    assert config.posix_shells == ("dash", "busybox-ash")
    assert dict(config.posix_tests) == {
        "dash": "python3 tests/harness.py --target-shell=dash",
        "busybox-ash": "python3 tests/harness.py --target-shell=busybox-ash",
    }
    assert config.posix_libraries == ("lib/common.sh",)
    assert config.strict_overrides[0].required_options == ("u",)
