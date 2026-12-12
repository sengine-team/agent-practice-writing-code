"""Fast PostToolUse hook and Stop gate hook."""

from __future__ import annotations

import json
import subprocess
import time
from typing import TYPE_CHECKING

from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

POST = PLUGIN_DIR / "hooks/common/post_edit.sh"
GROK_POST = PLUGIN_DIR / "hooks/common/grok_post_edit.sh"
CODEX_POST = PLUGIN_DIR / "hooks/common/codex_post_edit.sh"
STOP = PLUGIN_DIR / "hooks/common/coarse_check.sh"
CORPUS = PLUGIN_DIR / "tests/fixtures/corpus"


def _event(path: Path) -> str:
    return json.dumps({"tool_input": {"file_path": str(path)}})


def test_post_hook_reports_html_defect_under_100ms(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text(
        (CORPUS / "html5/onclick.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    started = time.perf_counter()
    result = subprocess.run(
        ["bash", str(POST)],
        input=_event(path),
        check=False,
        capture_output=True,
        text=True,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000
    assert result.returncode == 0
    assert "xss" in result.stdout
    assert elapsed_ms < 100, elapsed_ms


def test_post_hook_runs_xmllint_for_xhtml(tmp_path: Path) -> None:
    path = tmp_path / "page.xhtml"
    path.write_text(
        (CORPUS / "xhtml5/not-well-formed.xhtml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    result = subprocess.run(
        ["bash", str(POST)],
        input=_event(path),
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "xmllint" in result.stdout or "unclosed" in result.stdout


def test_grok_adapter_reads_camel_case_file_path(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text(
        (CORPUS / "html5/onclick.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    result = subprocess.run(
        ["bash", str(GROK_POST)],
        input=json.dumps({"toolInput": {"filePath": str(path)}}),
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "xss" in result.stdout


def test_codex_adapter_reads_apply_patch_path(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text(
        (CORPUS / "html5/onclick.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    patch = f"*** Begin Patch\n*** Update File: {path}\n@@\n-old\n+new\n*** End Patch\n"
    result = subprocess.run(
        ["bash", str(CODEX_POST)],
        input=json.dumps({"tool_input": {"command": patch}}),
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "xss" in result.stdout


def test_codex_adapter_reads_move_destination(tmp_path: Path) -> None:
    source = tmp_path / "old.html"
    dest = tmp_path / "page.html"
    dest.write_text(
        (CORPUS / "html5/onclick.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    patch = (
        "*** Begin Patch\n"
        f"*** Update File: {source}\n"
        f"*** Move to: {dest}\n"
        "@@\n-old\n+new\n"
        "*** End Patch\n"
    )
    result = subprocess.run(
        ["bash", str(CODEX_POST)],
        input=json.dumps({"tool_input": {"command": patch}}),
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "xss" in result.stdout


def test_codex_adapter_keeps_update_before_delete(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text(
        (CORPUS / "html5/onclick.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    patch = (
        "*** Begin Patch\n"
        f"*** Update File: {path}\n"
        "@@\n-old\n+new\n"
        f"*** Delete File: {tmp_path / 'gone.html'}\n"
        "*** End Patch\n"
    )
    result = subprocess.run(
        ["bash", str(CODEX_POST)],
        input=json.dumps({"tool_input": {"command": patch}}),
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "xss" in result.stdout


def test_post_hook_is_silent_for_unrelated_files(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("hello\n", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(POST)],
        input=_event(path),
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert result.stdout == ""


def test_stop_hook_refuses_tracked_opt_in(tmp_path: Path) -> None:
    marker = tmp_path / ".claude"
    marker.mkdir()
    tracked = marker / "writing-html-gate.local"
    tracked.write_text("", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "add", ".claude/writing-html-gate.local"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    result = subprocess.run(
        ["bash", str(STOP)],
        input="{}",
        check=False,
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert result.returncode == 0
    assert result.stdout == ""


def test_stop_hook_is_silent_without_opt_in(tmp_path: Path) -> None:
    result = subprocess.run(
        ["bash", str(STOP)],
        input="{}",
        check=False,
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert result.returncode == 0
    assert result.stdout == ""


def test_stop_hook_reports_gate_findings(tmp_path: Path) -> None:
    marker = tmp_path / ".claude"
    marker.mkdir()
    (marker / "writing-html-gate.local").write_text("", encoding="utf-8")
    (tmp_path / "page.html").write_text(
        (CORPUS / "html5/missing-alt.html").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    result = subprocess.run(
        ["bash", str(STOP)],
        input="{}",
        check=False,
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert result.returncode == 0
    assert "alt" in result.stdout
