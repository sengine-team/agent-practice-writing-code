"""A broken helper is reported on stderr and never blocks the edit."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def plugin(tmp_path: Path) -> Path:
    copy = tmp_path / "plugin"
    shutil.copytree(PLUGIN_DIR / "hooks/common", copy / "hooks/common")
    (copy / "skills/writing-html").mkdir(parents=True)
    return copy


@pytest.fixture(scope="module")
def page(tmp_path_factory: pytest.TempPathFactory) -> Path:
    repo = tmp_path_factory.mktemp("repo")
    (repo / ".claude").mkdir()
    subprocess.run(["git", "init", "-q", "--template="], cwd=repo, check=True)
    (repo / ".claude/writing-html-gate.local").touch()
    path = repo / "page.html"
    path.write_text("<p>hello</p>\n", encoding="utf-8")
    return path


def _run(plugin: Path, hook: str, page: Path) -> subprocess.CompletedProcess[str]:
    event = {"tool_input": {"file_path": str(page)}}
    result = subprocess.run(
        ["bash", str(plugin / "hooks/common" / hook)],
        input=json.dumps(event),
        text=True,
        capture_output=True,
        check=False,
        cwd=page.parent,
    )
    assert result.returncode == 0
    return result


@pytest.mark.parametrize(
    "hook", ["post_edit.sh", "grok_post_edit.sh", "codex_post_edit.sh"]
)
def test_broken_fast_checker_is_reported(plugin: Path, page: Path, hook: str) -> None:
    (plugin / "hooks/common/html_fast_check.py").write_text(
        "raise SystemExit(7)\n", encoding="utf-8"
    )
    result = _run(plugin, hook, page)
    assert result.stdout == ""
    assert "writing-html hook: html_fast_check.py exited 7" in result.stderr


def test_missing_post_body_is_reported(plugin: Path, page: Path) -> None:
    (plugin / "hooks/common/post_edit.sh").unlink()
    result = _run(plugin, "grok_post_edit.sh", page)
    assert "writing-html hook: post_edit.sh exited 127" in result.stderr


def test_stop_reports_advice_it_could_not_write(
    plugin: Path, page: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (plugin / "skills/writing-html/resolve_gate.sh").write_text(
        "echo found; exit 1\n", encoding="utf-8"
    )
    fake = plugin / "bin/python3"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\nexit 5\n", encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake.parent}:{os.environ['PATH']}")
    result = _run(plugin, "coarse_check.sh", page)
    assert result.stdout == ""
    assert "writing-html hook: the gate exited 1" in result.stderr
    assert "found" in result.stderr


def test_undecodable_conventions_file_is_named_without_a_traceback(
    page: Path, tmp_path: Path
) -> None:
    repo = shutil.copytree(page.parent, tmp_path / "repo")
    conventions = repo / "html-conventions.toml"
    conventions.write_bytes(b'[html]\nprofile = "\xff"\n')
    for hook in ("post_edit.sh", "coarse_check.sh"):
        result = _run(PLUGIN_DIR, hook, repo / "page.html")
        assert f"{conventions}: " in result.stdout
        assert "can't decode byte 0xff" in result.stdout
        assert "Traceback" not in result.stdout + result.stderr
