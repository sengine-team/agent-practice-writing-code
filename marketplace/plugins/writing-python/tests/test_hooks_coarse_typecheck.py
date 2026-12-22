"""Tests for coarse_typecheck.sh opt-in, runner execution and Codex Stop adapter."""

from __future__ import annotations

import json
import shlex
import stat
import subprocess
from typing import TYPE_CHECKING

import pytest
from coarse_test_helpers import (
    _CODEX,
    _GROK,
    _init_git,
    _makefile_repo,
    _opt_in,
    _run_coarse,
)

if TYPE_CHECKING:
    from pathlib import Path


def test_no_opt_in_silent(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@echo fail; exit 1")
    r = _run_coarse(repo)
    assert r.returncode == 0
    assert "additionalContext" not in r.stdout
    assert r.stdout.strip() == ""


def test_makefile_typecheck_fail_advisory(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body='@echo "TYPE_ERROR_HERE"; exit 1')
    _opt_in(repo)
    r = _run_coarse(repo)
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert "additionalContext" in r.stdout
    payload = json.loads(r.stdout)
    assert payload["hookSpecificOutput"]["hookEventName"] == "Stop"
    ctx = payload["hookSpecificOutput"]["additionalContext"]
    assert "TYPE_ERROR_HERE" in ctx
    assert "make typecheck" in ctx
    assert "never satisfy" in ctx.lower() or "DONE" in ctx


def test_codex_stop_translates_failure_to_system_message(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body='@echo "TYPE_ERROR"; exit 1')
    _opt_in(repo)
    result = _run_coarse(repo, script=_CODEX)
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert set(payload) == {"systemMessage"}
    assert "TYPE_ERROR" in payload["systemMessage"]
    assert "hookSpecificOutput" not in payload


def _fake_hook(tmp_path: Path, stdout: str, rc: int) -> Path:
    hook = tmp_path / "fake-hook.sh"
    hook.write_text(
        f"#!/usr/bin/env bash\nprintf '%s' {shlex.quote(stdout)}\nexit {rc}\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)
    return hook


@pytest.mark.parametrize(("stdout", "rc"), [("{", 0), ("child failed", 9)])
def test_codex_stop_child_failure_is_silent(
    tmp_path: Path, stdout: str, rc: int
) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@true")
    child = _fake_hook(tmp_path, stdout, rc)
    result = _run_coarse(
        repo,
        script=_CODEX,
        env={"WRITING_PYTHON_COARSE_BODY": str(child)},
    )
    assert result.returncode == 0
    assert result.stdout == result.stderr == ""


def test_codex_stop_parser_failure_is_silent(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@true")
    result = _run_coarse(
        repo,
        script=_CODEX,
        env={"WRITING_PYTHON_PYTHON": str(tmp_path / "missing-python")},
    )
    assert result.returncode == 0
    assert result.stdout == result.stderr == ""


def test_codex_stop_missing_coarse_body_is_silent(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@true")
    result = _run_coarse(
        repo,
        script=_CODEX,
        env={"WRITING_PYTHON_COARSE_BODY": str(tmp_path / "missing-hook")},
    )
    assert result.returncode == 0
    assert result.stdout == result.stderr == ""


def _failing_parser(tmp_path: Path) -> Path:
    parser = tmp_path / "failing-python"
    parser.write_text(
        '#!/usr/bin/env bash\nif [ "${1:-}" = --version ]; then exit 0; fi\nexit 7\n',
        encoding="utf-8",
    )
    parser.chmod(0o755)
    return parser


def test_codex_stop_available_parser_failure_is_silent(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@true")
    child = _fake_hook(tmp_path, '{"hookSpecificOutput":{}}', 0)
    result = _run_coarse(
        repo,
        script=_CODEX,
        env={
            "WRITING_PYTHON_PYTHON": str(_failing_parser(tmp_path)),
            "WRITING_PYTHON_COARSE_BODY": str(child),
        },
    )
    assert result.returncode == 0
    assert result.stdout == result.stderr == ""


def test_makefile_typecheck_ok_silent(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@true")
    _opt_in(repo)
    r = _run_coarse(repo)
    assert r.returncode == 0
    assert "additionalContext" not in r.stdout
    assert r.stdout.strip() == ""


def test_uv_run_typecheck_inert_without_venv(tmp_path: Path) -> None:
    """pyproject branch resolves typecheck: uv run basedpyright; no .venv → no-op."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text("[tool.ruff]\n", encoding="utf-8")
    _init_git(repo)
    _opt_in(repo)
    assert not (repo / ".venv").exists()
    r = _run_coarse(repo)
    assert r.returncode == 0
    assert r.stdout.strip() == ""
    assert "additionalContext" not in r.stdout


def test_uv_run_typecheck_inert_when_venv_lacks_tool(tmp_path: Path) -> None:
    """Regression: empty .venv + uv run basedpyright must not emit spawn-fail advisory."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text("[tool.ruff]\n", encoding="utf-8")
    venv_bin = repo / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    # Directory exists but basedpyright is not installed in the project env.
    assert not (venv_bin / "basedpyright").exists()
    _init_git(repo)
    _opt_in(repo)
    r = _run_coarse(repo)
    assert r.returncode == 0
    assert r.stdout.strip() == ""
    assert "additionalContext" not in r.stdout
    assert "Failed to spawn" not in r.stdout
    assert "Failed to spawn" not in r.stderr


def test_bare_typecheck_inert_when_tool_not_on_path(
    tmp_path: Path, monkeypatch: object
) -> None:
    """Bare typecheck line with no executable on PATH → silent unknown."""
    repo = tmp_path / "repo"
    repo.mkdir()
    # No [tool.ruff] → bare branch; typecheck defaults to basedpyright
    (repo / "README").write_text("x\n", encoding="utf-8")
    _init_git(repo)
    _opt_in(repo)
    # System bins only (bash/git/sed/python3) — no basedpyright on PATH.
    # Empty PATH would also hide bash from subprocess, which is not under test.
    r = _run_coarse(repo, env={"PATH": "/usr/bin:/bin"})
    assert r.returncode == 0
    assert r.stdout.strip() == ""
    assert "additionalContext" not in r.stdout


def test_bare_typechecker_runs_from_repo_venv_when_absent_from_path(
    tmp_path: Path,
) -> None:
    """Availability via repo .venv must also make the bare checker executable."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README").write_text("x\n", encoding="utf-8")
    checker = repo / ".venv" / "bin" / "basedpyright"
    checker.parent.mkdir(parents=True)
    invocation = tmp_path / "checker-invoked"
    checker.write_text(
        "#!/bin/sh\n"
        f"printf invoked > {shlex.quote(str(invocation))}\n"
        "printf 'VENV_CHECKER_TYPE_ERROR\\n' >&2\n"
        "exit 1\n",
        encoding="utf-8",
    )
    checker.chmod(0o755)
    _init_git(repo)
    _opt_in(repo)

    result = _run_coarse(repo, env={"PATH": "/usr/bin:/bin"})

    assert result.returncode == 0
    assert invocation.read_text(encoding="utf-8") == "invoked"
    assert "VENV_CHECKER_TYPE_ERROR" in result.stdout
    assert "command not found" not in result.stdout.lower()
    assert "not found" not in result.stdout.lower()


def test_available_typechecker_errors_advisory(tmp_path: Path) -> None:
    """When the resolved checker runs and reports type errors → advisory JSON.

    Uses Makefile so we do not depend on ``uv run`` package resolution; the
    availability path for uv-run is covered by the missing-tool regression.
    """
    fake = tmp_path / "fake_typecheck.sh"
    fake.write_text(
        "#!/bin/sh\necho 'error: Type error in mod.py' >&2\nexit 1\n",
        encoding="utf-8",
    )
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    repo = _makefile_repo(tmp_path, typecheck_body=f"@{fake}")
    _opt_in(repo)
    r = _run_coarse(repo)
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert "additionalContext" in r.stdout
    assert "Type error" in r.stdout
    payload = json.loads(r.stdout)
    assert payload["hookSpecificOutput"]["hookEventName"] == "Stop"


def test_available_typechecker_success_silent(tmp_path: Path) -> None:
    fake = tmp_path / "fake_typecheck_ok.sh"
    fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    repo = _makefile_repo(tmp_path, typecheck_body=f"@{fake}")
    _opt_in(repo)
    r = _run_coarse(repo)
    assert r.returncode == 0
    assert r.stdout.strip() == ""


def test_tracked_marker_silent(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@echo boom; exit 1")
    marker = repo / ".claude" / "writing-python-gate.local"
    marker.parent.mkdir(parents=True)
    marker.write_text("")
    subprocess.run(["git", "add", "-f", str(marker)], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "m"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    r = _run_coarse(repo)
    assert r.returncode == 0
    assert "additionalContext" not in r.stdout


def test_host_wrappers_delegate_to_shared_body() -> None:
    """Codex/Grok wrappers only exec shared coarse_typecheck.sh (no duplicated logic)."""
    for path in (_CODEX, _GROK):
        text = path.read_text(encoding="utf-8")
        assert "coarse_typecheck.sh" in text
        assert "Failed to spawn" not in text
        assert "venv/bin" not in text
