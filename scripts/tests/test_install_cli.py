"""CLI selection, dry-run, detection and invocation checks for install.sh."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from install_test_helpers import make_environment, run_install

if TYPE_CHECKING:
    from pathlib import Path

    from install_test_helpers import FastInstall


def test_invalid_host_and_language_lists_fail_with_usage_status(tmp_path: Path) -> None:
    environment, _ = make_environment(tmp_path, ())

    host_result = run_install(environment, "--host", "claude,nope")
    lang_result = run_install(environment, "--lang", "python,none")

    assert host_result.returncode == 2
    assert lang_result.returncode == 2
    assert not (tmp_path / "data").exists()


def test_qml_fails_before_host_or_staging_mutation(tmp_path: Path) -> None:
    environment, log = make_environment(tmp_path, ("claude",))

    result = run_install(environment, "--host", "claude", "--lang", "qml")

    assert result.returncode == 1
    assert "does not ship a writing-qml plugin" in result.stderr
    assert not (tmp_path / "data").exists()
    assert not log.exists()


def test_explicit_missing_host_fails_before_staging(tmp_path: Path) -> None:
    environment, _ = make_environment(tmp_path, ("claude",))

    result = run_install(environment, "--host", "all")

    assert result.returncode == 1
    assert "Required host CLI missing: codex" in result.stderr
    assert not (tmp_path / "data").exists()


def test_dry_run_does_not_create_staging_or_call_a_host(tmp_path: Path) -> None:
    environment, log = make_environment(tmp_path, ("claude",))

    result = run_install(
        environment, "--host", "claude", "--lang", "python", "--dry-run"
    )

    assert result.returncode == 0, result.stderr
    assert "claude plugin install writing-python" in result.stdout
    assert not (tmp_path / "data").exists()
    assert not log.exists()


def test_none_builds_artifacts_without_host_registration(tmp_path: Path) -> None:
    environment, log = make_environment(tmp_path, ())

    result = run_install(environment, "--host", "none")

    assert result.returncode == 0, result.stderr
    stage = tmp_path / "data/agent-practices/agent-practice-writing-code"
    for host in ("claude", "codex", "agy"):
        assert (stage / f"{host}-local").is_symlink()
    assert not log.exists()


@pytest.mark.parametrize("host", ["claude", "codex", "grok", "agy"])
def test_auto_selects_only_detected_host(
    tmp_path: Path, host: str, run_fast_install: FastInstall
) -> None:
    environment, log = make_environment(tmp_path, (host,), ("writing-bash",))

    result = run_fast_install(environment, "--lang", "bash")

    assert result.returncode == 0, result.stderr
    calls = log.read_text(encoding="utf-8")
    assert f"{host} plugin" in calls
    for other in {"claude", "codex", "grok", "agy"}.difference({host}):
        assert f"{other} plugin" not in calls


def test_install_works_when_invoked_outside_the_checkout(tmp_path: Path) -> None:
    environment, log = make_environment(tmp_path, ("claude",), ("writing-python",))
    outside = tmp_path / "elsewhere"
    outside.mkdir()

    result = run_install(
        environment, "--host", "claude", "--lang", "python", cwd=outside
    )

    assert result.returncode == 0, result.stderr
    assert "writing-python@agent-practice-writing-code-local" in log.read_text(
        encoding="utf-8"
    )
