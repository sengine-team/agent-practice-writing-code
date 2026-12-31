"""A broken helper is reported on stderr and never blocks the edit."""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

GATE = "skills/writing-css/resolve_gate.sh"


@pytest.fixture
def plugin(tmp_path: Path) -> Path:
    """A copy of the plugin whose helpers a test may break."""
    copy = tmp_path / "plugin"
    shutil.copytree(PLUGIN_DIR / "hooks/common", copy / "hooks/common")
    (copy / GATE).parent.mkdir(parents=True)
    shutil.copy2(PLUGIN_DIR / GATE, copy / GATE)
    return copy


@pytest.fixture(scope="module")
def css(tmp_path_factory: pytest.TempPathFactory) -> Path:
    repo = tmp_path_factory.mktemp("repo")
    (repo / ".claude").mkdir()
    subprocess.run(["git", "init", "-q", "--template="], cwd=repo, check=True)
    (repo / ".claude/writing-css-gate.local").touch()
    path = repo / "app.css"
    path.write_text(".x { color: red !important; }\n", encoding="utf-8")
    return path


def _run(
    plugin: Path, hook: str, css: Path, monkeypatch: pytest.MonkeyPatch
) -> subprocess.CompletedProcess[str]:
    monkeypatch.setenv("TMPDIR", str(plugin.parent))
    event = {"session_id": "broken", "tool_input": {"file_path": str(css)}}
    result = subprocess.run(
        ["bash", str(plugin / "hooks/common" / hook)],
        input=json.dumps(event),
        text=True,
        capture_output=True,
        check=False,
        cwd=css.parent,
    )
    assert result.returncode == 0
    return result


@pytest.mark.parametrize(
    "hook", ["post_edit.sh", "grok_post_edit.sh", "codex_post_edit.sh"]
)
def test_broken_awk_program_is_reported(
    plugin: Path, css: Path, hook: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    (plugin / "hooks/common/css_fast_check.awk").write_text("BEGIN {", encoding="utf-8")
    result = _run(plugin, hook, css, monkeypatch)
    assert result.stdout == ""
    assert "writing-css hook: css_fast_check.awk exited" in result.stderr
    assert str(css) in result.stderr


@pytest.mark.parametrize("hook", ["coarse_check.sh", "grok_coarse_check.sh"])
def test_silent_gate_failure_is_reported(
    plugin: Path, css: Path, hook: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(plugin, "post_edit.sh", css, monkeypatch)
    (plugin / GATE).write_text("exit 9\n", encoding="utf-8")
    result = _run(plugin, hook, css, monkeypatch)
    assert result.stdout == ""
    assert "writing-css hook: the gate exited 9" in result.stderr


def test_codex_stop_passes_on_the_failure(
    plugin: Path, css: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(plugin, "post_edit.sh", css, monkeypatch)
    (plugin / GATE).write_text("exit 9\n", encoding="utf-8")
    result = _run(plugin, "codex_coarse_check.sh", css, monkeypatch)
    assert "writing-css hook: the gate exited 9" in result.stderr


@pytest.mark.parametrize(
    "hook", ["grok_coarse_check.sh", "codex_coarse_check.sh", "grok_post_edit.sh"]
)
def test_missing_hook_body_is_reported(
    plugin: Path, css: Path, hook: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    (plugin / "hooks/common/coarse_check.sh").unlink()
    (plugin / "hooks/common/post_edit.sh").unlink()
    result = _run(plugin, hook, css, monkeypatch)
    assert result.stdout == ""
    assert f"writing-css hook: {hook}" in result.stderr


def test_gate_findings_stay_out_of_stderr(
    plugin: Path, css: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(plugin, "post_edit.sh", css, monkeypatch)
    (plugin / GATE).write_text("echo found; exit 1\n", encoding="utf-8")
    result = _run(plugin, "coarse_check.sh", css, monkeypatch)
    assert "found" in result.stdout
    assert result.stderr == ""
