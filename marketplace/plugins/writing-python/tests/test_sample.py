"""Port of test-sample.bash — validate python-conventions.sample.md structure."""

from __future__ import annotations

import re

from conftest import SKILL_DIR

_SAMPLE_TEXT = (SKILL_DIR / "python-conventions.sample.md").read_text()


def test_sample_gate_section() -> None:
    assert re.search(r"^## Gate", _SAMPLE_TEXT, re.MULTILINE), (
        "python-conventions.sample.md must contain a '## Gate' section"
    )


def test_sample_deltas() -> None:
    assert re.search(r"Deltas", _SAMPLE_TEXT, re.IGNORECASE), (
        "python-conventions.sample.md must contain 'Deltas'"
    )


def test_sample_optin() -> None:
    assert "Opt-in" in _SAMPLE_TEXT, (
        "python-conventions.sample.md must contain 'Opt-in'"
    )


def test_sample_hook_marker_path() -> None:
    assert "writing-python-gate.local" in _SAMPLE_TEXT, (
        "sample must document the PostToolUse opt-in marker path"
    )


def test_sample_marker_enables_all_host_advisories() -> None:
    marker_section = _SAMPLE_TEXT.split("## Writing-python PostToolUse opt-in", 1)[1]
    marker_section = marker_section.split("## Brownfield", 1)[0]
    assert "Claude, Codex, and Grok" in marker_section
    assert "Claude advisory hook" not in marker_section
    assert "Claude and Codex load plugin-owned hooks" in marker_section


def test_sample_grok_requires_native_hook_install_before_marker() -> None:
    marker_section = _SAMPLE_TEXT.split("## Writing-python PostToolUse opt-in", 1)[1]
    marker_section = marker_section.split("## Brownfield", 1)[0]
    assert "Grok first requires `hooks/grok/install_grok_hooks.sh`" in marker_section
    assert re.search(
        r"persistent marker enables the installed\s+Grok hook", marker_section
    )


def test_sample_brownfield_pointer() -> None:
    assert "python-brownfield.md" in _SAMPLE_TEXT, (
        "sample must point at the brownfield lazy ref"
    )


def test_sample_documents_codex_hook_lifecycle() -> None:
    assert "hooks/codex/hooks.json" in _SAMPLE_TEXT
    assert re.search(r"UI|event-stream", _SAMPLE_TEXT, re.IGNORECASE)
    assert "/hooks" in _SAMPLE_TEXT
    assert "--rollback" in _SAMPLE_TEXT


def test_sample_documents_cross_host_python_touch_guard() -> None:
    assert re.search(r"same (host|host,).*repo.*session", _SAMPLE_TEXT, re.IGNORECASE | re.DOTALL)
    assert re.search(r"existing .*\.py|existing Python", _SAMPLE_TEXT, re.IGNORECASE)
    assert re.search(r"Bash[- ]only.*silent", _SAMPLE_TEXT, re.IGNORECASE | re.DOTALL)
