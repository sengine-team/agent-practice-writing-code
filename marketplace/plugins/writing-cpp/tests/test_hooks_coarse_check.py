"""Tests for coarse_check.sh (Stop advisory)."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR
from hook_support import (
    git_init,
    make_executable,
    make_repo,
    opt_in,
    requires_hook_toolchain,
)

if TYPE_CHECKING:
    from pathlib import Path

_COARSE = PLUGIN_DIR / "hooks" / "common" / "coarse_check.sh"
_LEDGER = PLUGIN_DIR / "hooks" / "common" / "cpp_touch_ledger.py"
_POST = PLUGIN_DIR / "hooks" / "common" / "post_edit.sh"


def _run_coarse(
    repo: Path,
    *,
    env: dict[str, str] | None = None,
    event: dict[str, str] | None = None,
    record_touch: bool = True,
) -> subprocess.CompletedProcess[str]:
    e = os.environ.copy()
    e["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_DIR)
    e["WRITING_CPP_HOOK_HOST"] = "claude"
    e["WRITING_CPP_TOUCH_STATE_DIR"] = str(repo.parent / "touch-state")
    if env:
        e.update(env)
    hook_event = event if event is not None else {"session_id": "test-session"}
    if record_touch:
        subprocess.run(
            ["python3", str(_LEDGER), "record", str(repo)],
            input=json.dumps(hook_event),
            text=True,
            env=e,
            check=True,
        )
    return subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps(hook_event),
        capture_output=True,
        text=True,
        env=e,
        cwd=repo,
    )


def test_without_cpp_touch_skips_resolver(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, lint_body='@echo "SHOULD_NOT_RUN"; exit 1')
    _opt_in(repo)
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)

    result = _run_coarse(
        repo,
        env={"WRITING_CPP_GATE_RESOLVER": str(resolver)},
        record_touch=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert not resolver_log.exists()


def test_cpp_touch_is_consumed_after_one_stop(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, lint_body='@echo "LINT_ERROR"; exit 1')
    _opt_in(repo)

    first = _run_coarse(repo)
    second = _run_coarse(repo, record_touch=False)

    assert "LINT_ERROR" in first.stdout
    assert second.stdout == ""


def test_session_runs_once_only_after_cpp_edit(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, lint_body="@true")
    target = repo / "module.cpp"
    target.write_text("int f() { return 0; }\n", encoding="utf-8")
    state = tmp_path / "touch-state"
    resolver_calls = tmp_path / "resolver.log"
    recipe_calls = tmp_path / "recipe.log"
    recipe = tmp_path / "recipe.sh"
    recipe.write_text(
        f"#!/usr/bin/env bash\nprintf called >> {shlex.quote(str(recipe_calls))}\n",
        encoding="utf-8",
    )
    recipe.chmod(0o755)
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        "#!/usr/bin/env bash\n"
        f"printf called >> {shlex.quote(str(resolver_calls))}\n"
        f"printf 'lint: bash %s\\n' {shlex.quote(str(recipe))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    post_event = {
        "session_id": "shared-session",
        "tool_input": {"file_path": str(target)},
    }
    stop_event = {"session_id": "shared-session"}
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(state),
        "WRITING_CPP_GATE_RESOLVER": str(resolver),
    }

    post = subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps(post_event),
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
    )
    _opt_in(repo)
    first = subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps(stop_event),
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
    )
    second = subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps(stop_event),
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
    )

    assert post.returncode == first.returncode == second.returncode == 0
    assert resolver_calls.read_text(encoding="utf-8") == "called"
    assert recipe_calls.read_text(encoding="utf-8") == "called"


@pytest.mark.parametrize("git_failure", [False, True])
def test_non_git_nested_edit_uses_hook_cwd_as_shared_root(
    tmp_path: Path, git_failure: bool
) -> None:
    project = tmp_path / "project"
    target = project / "pkg" / "module.cpp"
    target.parent.mkdir(parents=True)
    target.write_text("int f() { return 0; }\n", encoding="utf-8")
    state = tmp_path / "touch-state"
    recipe_log = tmp_path / "recipe.log"
    recipe = tmp_path / "recipe.sh"
    recipe.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(recipe_log))}\n",
        encoding="utf-8",
    )
    recipe.chmod(0o755)
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf 'lint: bash %s\\n' {shlex.quote(str(recipe))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(state),
        "WRITING_CPP_GATE_RESOLVER": str(resolver),
    }
    if git_failure:
        failing_git = tmp_path / "dubious-git.sh"
        failing_git.write_text("#!/usr/bin/env bash\nexit 128\n", encoding="utf-8")
        failing_git.chmod(0o755)
        env["WRITING_CPP_GIT"] = str(failing_git)
    event = {
        "session_id": "non-git-session",
        "tool_input": {"file_path": str(target)},
    }
    post = subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        cwd=project,
        env=env,
    )
    _opt_in(project)

    stop = subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps({"session_id": "non-git-session"}),
        capture_output=True,
        text=True,
        cwd=project,
        env=env,
    )

    assert post.returncode == stop.returncode == 0
    assert recipe_log.read_text(encoding="utf-8") == "called"


def test_post_edit_records_the_edited_files_git_repository(tmp_path: Path) -> None:
    first_parent = tmp_path / "first-parent"
    second_parent = tmp_path / "second-parent"
    first_parent.mkdir()
    second_parent.mkdir()
    first_repo = _makefile_repo(first_parent, lint_body="@true")
    second_repo = _makefile_repo(second_parent, lint_body="@true")
    target = second_repo / "module.cpp"
    target.write_text("int f() { return 0; }\n", encoding="utf-8")
    state = tmp_path / "touch-state"
    recipe_log = tmp_path / "recipe.log"
    recipe = tmp_path / "recipe.sh"
    recipe.write_text(
        f"#!/usr/bin/env bash\nprintf called >> {shlex.quote(str(recipe_log))}\n",
        encoding="utf-8",
    )
    recipe.chmod(0o755)
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf 'lint: bash %s\\n' {shlex.quote(str(recipe))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(state),
        "WRITING_CPP_GATE_RESOLVER": str(resolver),
    }
    session = {"session_id": "cross-repository-session"}
    post_event = {
        **session,
        "tool_input": {"file_path": str(target)},
    }
    post = subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps(post_event),
        capture_output=True,
        text=True,
        cwd=first_repo,
        env=env,
    )
    _opt_in(first_repo)
    _opt_in(second_repo)

    first_stop = subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps(session),
        capture_output=True,
        text=True,
        cwd=first_repo,
        env=env,
    )
    assert first_stop.returncode == 0
    assert first_stop.stdout == ""
    assert not recipe_log.exists()
    second_stop = subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps(session),
        capture_output=True,
        text=True,
        cwd=second_repo,
        env=env,
    )

    assert post.returncode == second_stop.returncode == 0
    assert recipe_log.read_text(encoding="utf-8") == "called"


def test_failed_git_discovery_rejects_external_edited_path(tmp_path: Path) -> None:
    project = _makefile_repo(tmp_path, lint_body="@true")
    external_dir = tmp_path / "project-prefix-collision"
    external_dir.mkdir()
    target = external_dir / "module.cpp"
    target.write_text("int f() { return 0; }\n", encoding="utf-8")
    state = tmp_path / "touch-state"
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    failing_git = tmp_path / "failing-git.sh"
    failing_git.write_text("#!/usr/bin/env bash\nexit 128\n", encoding="utf-8")
    failing_git.chmod(0o755)
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(state),
        "WRITING_CPP_GATE_RESOLVER": str(resolver),
        "WRITING_CPP_GIT": str(failing_git),
    }
    session = {"session_id": "unknown-external-root"}
    post = subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps({**session, "tool_input": {"file_path": str(target)}}),
        capture_output=True,
        text=True,
        cwd=project,
        env=env,
    )
    _opt_in(project)

    stop = subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps(session),
        capture_output=True,
        text=True,
        cwd=project,
        env=env,
    )

    assert post.returncode == stop.returncode == 0
    assert post.stdout == stop.stdout == ""
    assert not resolver_log.exists()


@pytest.mark.parametrize("external_target", [True, False])
def test_failed_git_discovery_uses_resolved_symlink_target(
    tmp_path: Path, external_target: bool
) -> None:
    project = _makefile_repo(tmp_path, lint_body="@true")
    target_dir = tmp_path / "external" if external_target else project / "pkg"
    target_dir.mkdir()
    target = target_dir / 'target with "quotes"\nand newline.cpp'
    target.write_text("int f() { return 0; }\n", encoding="utf-8")
    link = project / "linked module.cpp"
    link.symlink_to(target)
    state = tmp_path / "touch-state"
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n"
        "printf 'lint: true\\n'\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    failing_git = tmp_path / "failing-git.sh"
    failing_git.write_text("#!/usr/bin/env bash\nexit 128\n", encoding="utf-8")
    failing_git.chmod(0o755)
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(state),
        "WRITING_CPP_GATE_RESOLVER": str(resolver),
        "WRITING_CPP_GIT": str(failing_git),
    }
    session = {"session_id": "symlink-root-session"}
    post = subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps({**session, "tool_input": {"file_path": str(link)}}),
        capture_output=True,
        text=True,
        cwd=project,
        env=env,
    )
    _opt_in(project)

    stop = subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps(session),
        capture_output=True,
        text=True,
        cwd=project,
        env=env,
    )

    assert post.returncode == stop.returncode == 0
    assert post.stdout == stop.stdout == ""
    assert resolver_log.exists() is (not external_target)


def test_literal_tilde_path_is_not_expanded_to_home(tmp_path: Path) -> None:
    project = _makefile_repo(tmp_path, lint_body="@true")
    literal_tilde = project / "~"
    literal_tilde.mkdir()
    target = literal_tilde / "literal module.cpp"
    target.write_text("int f() { return 0; }\n", encoding="utf-8")
    state = tmp_path / "touch-state"
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n"
        "printf 'lint: true\\n'\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(state),
        "WRITING_CPP_GATE_RESOLVER": str(resolver),
    }
    session = {"session_id": "literal-tilde-session"}
    post = subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps(
            {**session, "tool_input": {"file_path": "~/literal module.cpp"}}
        ),
        capture_output=True,
        text=True,
        cwd=project,
        env=env,
    )
    _opt_in(project)

    stop = subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps(session),
        capture_output=True,
        text=True,
        cwd=project,
        env=env,
    )

    assert post.returncode == stop.returncode == 0
    assert post.stdout == stop.stdout == ""
    assert resolver_log.read_text(encoding="utf-8") == "called"


def test_nonzero_git_with_stdout_does_not_supply_repository_identity(
    tmp_path: Path,
) -> None:
    project = _makefile_repo(tmp_path, lint_body="@true")
    external = tmp_path / "external-nonzero-git"
    external.mkdir()
    target = external / "module.cpp"
    target.write_text("int f() { return 0; }\n", encoding="utf-8")
    state = tmp_path / "touch-state"
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    failing_git = tmp_path / "stdout-failing-git.sh"
    failing_git.write_text(
        f"#!/usr/bin/env bash\nprintf '%s\\n' {shlex.quote(str(project))}\nexit 128\n",
        encoding="utf-8",
    )
    failing_git.chmod(0o755)
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(state),
        "WRITING_CPP_GATE_RESOLVER": str(resolver),
        "WRITING_CPP_GIT": str(failing_git),
    }
    session = {"session_id": "nonzero-git-stdout"}
    post = subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps({**session, "tool_input": {"file_path": str(target)}}),
        capture_output=True,
        text=True,
        cwd=project,
        env=env,
    )
    _opt_in(project)

    stop = subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps(session),
        capture_output=True,
        text=True,
        cwd=project,
        env=env,
    )

    assert post.returncode == stop.returncode == 0
    assert post.stdout == stop.stdout == ""
    assert not resolver_log.exists()


def test_non_cpp_edit_never_reaches_resolver(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, lint_body="@true")
    target = repo / "notes.md"
    target.write_text("notes\n", encoding="utf-8")
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    post_event = {
        "session_id": "session",
        "tool_input": {"file_path": str(target)},
    }
    stop_event = {"session_id": "session"}
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(tmp_path / "touch-state"),
        "WRITING_CPP_GATE_RESOLVER": str(resolver),
    }
    subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps(post_event),
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
        check=True,
    )
    _opt_in(repo)

    stop = subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps(stop_event),
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
    )

    assert stop.returncode == 0
    assert stop.stdout == ""
    assert not resolver_log.exists()


@pytest.mark.parametrize("mismatch", ["session", "repo"])
def test_rejects_mismatched_touch_marker(tmp_path: Path, mismatch: str) -> None:
    touched_repo = _makefile_repo(tmp_path, lint_body="@true")
    stop_repo = touched_repo
    target = touched_repo / "module.cpp"
    target.write_text("int f() { return 0; }\n", encoding="utf-8")
    state = tmp_path / "touch-state"
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(state),
        "WRITING_CPP_GATE_RESOLVER": str(resolver),
    }
    session = "touch-session"
    stop_session = session
    subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps(
            {"session_id": session, "tool_input": {"file_path": str(target)}}
        ),
        capture_output=True,
        text=True,
        cwd=touched_repo,
        env=env,
        check=True,
    )
    if mismatch == "session":
        stop_session = "other-session"
    else:
        other_parent = tmp_path / "other"
        other_parent.mkdir()
        stop_repo = _makefile_repo(other_parent, lint_body="@true")
    _opt_in(stop_repo)

    result = subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps({"session_id": stop_session}),
        capture_output=True,
        text=True,
        cwd=stop_repo,
        env=env,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert not resolver_log.exists()


@pytest.mark.parametrize(
    ("failure", "stdin_text"),
    [
        ("missing-session", "{}"),
        ("malformed-event", "{"),
        ("empty-session", ""),
        ("non-string-session", ""),
        ("missing-helper", '{"session_id":"session"}'),
        ("unusable-state", '{"session_id":"session"}'),
    ],
)
def test_stop_fails_open_before_resolver(
    tmp_path: Path, failure: str, stdin_text: str
) -> None:
    repo = _makefile_repo(tmp_path, lint_body="@true")
    _opt_in(repo)
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(tmp_path / "touch-state"),
        "WRITING_CPP_GATE_RESOLVER": str(resolver),
    }
    if failure in {"empty-session", "non-string-session"}:
        value: object = "" if failure == "empty-session" else 42
        stdin_text = json.dumps({"session_id": value})
    if failure == "missing-helper":
        subprocess.run(
            ["python3", str(_LEDGER), "record", str(repo)],
            input=stdin_text,
            text=True,
            env=env,
            check=True,
        )
        env["WRITING_CPP_TOUCH_LEDGER"] = str(tmp_path / "missing-ledger.py")
    elif failure == "unusable-state":
        unusable = tmp_path / "state-is-file"
        unusable.write_text("blocked\n", encoding="utf-8")
        env["WRITING_CPP_TOUCH_STATE_DIR"] = str(unusable)

    result = subprocess.run(
        ["bash", str(_COARSE)],
        input=stdin_text,
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert not resolver_log.exists()


@pytest.mark.parametrize("event", [{}, {"session_id": ""}])
def test_missing_session_is_silent_before_resolver(
    tmp_path: Path, event: dict[str, str]
) -> None:
    repo = _makefile_repo(tmp_path, lint_body="@true")
    _opt_in(repo)
    resolver = tmp_path / "resolver.sh"
    resolver.write_text("#!/usr/bin/env bash\nexit 99\n", encoding="utf-8")
    resolver.chmod(0o755)

    result = _run_coarse(
        repo,
        event=event,
        env={"WRITING_CPP_GATE_RESOLVER": str(resolver)},
        record_touch=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""


def test_unavailable_ledger_is_silent_before_resolver(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, lint_body="@true")
    _opt_in(repo)
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)

    result = _run_coarse(
        repo,
        env={
            "WRITING_CPP_GATE_RESOLVER": str(resolver),
            "WRITING_CPP_TOUCH_LEDGER": str(tmp_path / "missing-ledger.py"),
        },
        record_touch=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert not resolver_log.exists()


def test_unusable_state_location_is_silent_before_resolver(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, lint_body="@true")
    _opt_in(repo)
    unusable_state = tmp_path / "state-is-a-file"
    unusable_state.write_text("not a directory\n", encoding="utf-8")
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)

    result = _run_coarse(
        repo,
        env={
            "WRITING_CPP_GATE_RESOLVER": str(resolver),
            "WRITING_CPP_TOUCH_STATE_DIR": str(unusable_state),
        },
        record_touch=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert not resolver_log.exists()


_init_git = git_init
_opt_in = opt_in


def _makefile_repo(tmp_path: Path, *, lint_body: str) -> Path:
    """Repo with fmt/lint/test so resolve_gate picks the makefile branch."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "Makefile").write_text(
        f"fmt:\n\t@true\nlint:\n\t{lint_body}\ntest:\n\t@true\n",
        encoding="utf-8",
    )
    _init_git(repo)
    return repo


def test_no_opt_in_silent(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, lint_body="@echo fail; exit 1")
    r = _run_coarse(repo)
    assert r.returncode == 0
    assert "additionalContext" not in r.stdout
    assert r.stdout.strip() == ""


def test_makefile_lint_fail_advisory(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, lint_body='@echo "LINT_ERROR_HERE"; exit 1')
    _opt_in(repo)
    r = _run_coarse(repo)
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert "additionalContext" in r.stdout
    payload = json.loads(r.stdout)
    assert payload["hookSpecificOutput"]["hookEventName"] == "Stop"
    ctx = payload["hookSpecificOutput"]["additionalContext"]
    assert "LINT_ERROR_HERE" in ctx
    assert "make lint" in ctx
    assert "never satisfy" in ctx.lower() or "DONE" in ctx


def test_makefile_lint_ok_silent(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, lint_body="@true")
    _opt_in(repo)
    r = _run_coarse(repo)
    assert r.returncode == 0
    assert "additionalContext" not in r.stdout
    assert r.stdout.strip() == ""


def test_generic_lint_inert_when_cmake_is_not_on_path(tmp_path: Path) -> None:
    """No project gate -> the generic cmake && ninja && tidy lint line.

    Without cmake on PATH the lint line cannot run; the Stop advisory must stay silent rather
    than report "command not found" as a lint finding.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README").write_text("x\n", encoding="utf-8")
    _init_git(repo)
    _opt_in(repo)
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("bash", "git", "sed", "head", "python3", "env", "cat", "dirname"):
        found = shutil.which(name)
        if found is not None:
            (tools / name).symlink_to(found)
    r = _run_coarse(repo, env={"PATH": str(tools)})
    assert r.returncode == 0
    assert r.stdout.strip() == ""
    assert "additionalContext" not in r.stdout


def test_available_lint_errors_advisory(tmp_path: Path) -> None:
    """When the resolved checker runs and reports findings -> advisory JSON.

    Uses a Makefile so this does not depend on a real C++ toolchain; the availability path
    for the generic cmake line is covered separately.
    """
    fake = tmp_path / "fake_lint.sh"
    fake.write_text(
        "#!/bin/sh\necho 'warning: this is dead code' >&2\nexit 1\n",
        encoding="utf-8",
    )
    fake.chmod(fake.stat().st_mode | 0o111)
    repo = _makefile_repo(tmp_path, lint_body=f"@{fake}")
    _opt_in(repo)
    r = _run_coarse(repo)
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert "additionalContext" in r.stdout
    assert "dead code" in r.stdout
    payload = json.loads(r.stdout)
    assert payload["hookSpecificOutput"]["hookEventName"] == "Stop"


def test_available_lint_success_silent(tmp_path: Path) -> None:
    fake = tmp_path / "fake_lint_ok.sh"
    fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake.chmod(fake.stat().st_mode | 0o111)
    repo = _makefile_repo(tmp_path, lint_body=f"@{fake}")
    _opt_in(repo)
    r = _run_coarse(repo)
    assert r.returncode == 0
    assert r.stdout.strip() == ""


def test_tracked_marker_silent(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, lint_body="@echo boom; exit 1")
    marker = repo / ".claude" / "writing-cpp-gate.local"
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


@requires_hook_toolchain
def test_end_to_end_clean_project_is_silent(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "clean-cmake")
    r = _run_coarse(repo)
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert r.stdout.strip() == ""


@requires_hook_toolchain
def test_end_to_end_tidy_finding_is_advisory(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "fail-tidy")
    r = _run_coarse(repo)
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert "additionalContext" in r.stdout
    payload = json.loads(r.stdout)
    assert payload["hookSpecificOutput"]["hookEventName"] == "Stop"
    ctx = payload["hookSpecificOutput"]["additionalContext"]
    assert "modernize-use-nullptr" in ctx
    assert "never satisfy" in ctx.lower()


@requires_hook_toolchain
def test_stop_hook_runs_lint_line_once_after_a_cpp_edit(tmp_path: Path) -> None:
    """The edit arms the Stop check once; the resolver's lint: line runs once, then not again."""
    repo = make_repo(tmp_path, "clean-cmake", opted_in=False)
    target = repo / "src" / "greeter.cpp"
    recipe_calls = tmp_path / "recipe.log"
    recipe = make_executable(
        tmp_path / "recipe.sh",
        f"#!/usr/bin/env bash\nprintf called >> {shlex.quote(str(recipe_calls))}\n",
    )
    resolver_calls = tmp_path / "resolver.log"
    resolver = make_executable(
        tmp_path / "resolver.sh",
        "#!/usr/bin/env bash\n"
        f"printf '%s\\n' \"$*\" >> {shlex.quote(str(resolver_calls))}\n"
        f"printf 'lint: bash %s\\n' {shlex.quote(str(recipe))}\n"
        "printf 'test: ctest SHOULD_NOT_RUN\\n'\n",
    )
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(tmp_path / "touch-state"),
        "WRITING_CPP_GATE_RESOLVER": str(resolver),
    }
    _opt_in(repo)

    post = subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps({"session_id": "s", "tool_input": {"file_path": str(target)}}),
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
        check=False,
    )
    stops = [
        subprocess.run(
            ["bash", str(_COARSE)],
            input=json.dumps({"session_id": "s"}),
            capture_output=True,
            text=True,
            cwd=repo,
            env=env,
            check=False,
        )
        for _ in range(2)
    ]

    assert post.returncode == 0
    assert all(stop.returncode == 0 for stop in stops)
    assert recipe_calls.read_text(encoding="utf-8") == "called"
    # The post-edit hook may call the resolver in --run mode; the Stop hook calls print mode once.
    printed = [
        call
        for call in resolver_calls.read_text(encoding="utf-8").splitlines()
        if not call.startswith("--run")
    ]
    assert printed == [str(repo.resolve())]


def test_stop_hook_never_invokes_ctest(tmp_path: Path) -> None:
    """The resolver prints a test: line; the Stop hook takes only the lint: line."""
    repo = make_repo(tmp_path, "clean-cmake")
    ctest_log = tmp_path / "ctest.log"
    fake_ctest = make_executable(
        tmp_path / "ctest",
        f"#!/usr/bin/env bash\nprintf called >> {shlex.quote(str(ctest_log))}\n",
    )
    resolver = make_executable(
        tmp_path / "resolver.sh",
        "#!/usr/bin/env bash\n"
        "printf 'lint: true\\n'\n"
        f"printf 'test: {fake_ctest} --test-dir build\\n'\n",
    )

    r = _run_coarse(repo, env={"WRITING_CPP_GATE_RESOLVER": str(resolver)})

    assert r.returncode == 0
    assert not ctest_log.exists()


# --- infrastructure the generic lint line needs: stay silent when it cannot run ------------------

_FAKE_TOOLS = ("cmake", "ninja", "clang++", "clang-tidy", "run-clang-tidy")
_BASE_TOOLS = (
    "bash",
    "git",
    "sed",
    "head",
    "python3",
    "env",
    "cat",
    "dirname",
    "grep",
    "timeout",
)


def _fake_toolchain(tmp_path: Path, names: tuple[str, ...]) -> tuple[Path, Path]:
    """A PATH dir with the basic tools plus fakes of *names*.

    Each fake answers its probe (`--version`, or `--help` for run-clang-tidy) with exit 0
    and logs every other call to ``calls.log`` before failing the way a real CMake error does.
    """
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    for name in _BASE_TOOLS:
        found = shutil.which(name)
        if found is not None:
            (bin_dir / name).symlink_to(found)
    for name in names:
        _ = make_executable(
            bin_dir / name,
            "#!/bin/sh\n"
            'case "$1" in --version|--help) echo fake; exit 0 ;; esac\n'
            f'echo "{name} $*" >> {shlex.quote(str(log))}\n'
            'echo "CMake Error: The source directory does not contain CMakeLists.txt" >&2\n'
            "exit 1\n",
        )
    return bin_dir, log


def test_subdirectory_cmake_project_is_silent_and_runs_no_cmake(tmp_path: Path) -> None:
    """The CMake project lives in native/; the root print mode notes no CMakeLists.txt.

    Running the generic lint line at the root would surface CMake's own error as a lint
    finding. The Stop hook must stay silent and never invoke cmake there.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    _ = shutil.copytree(
        PLUGIN_DIR / "tests" / "fixtures" / "clean-cmake", repo / "native"
    )
    _init_git(repo)
    _opt_in(repo)
    bin_dir, log = _fake_toolchain(tmp_path, _FAKE_TOOLS)

    r = _run_coarse(
        repo,
        env={"PATH": str(bin_dir)},
        event={"session_id": "subdir-session"},
    )

    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "", r.stdout
    assert not log.exists(), log.read_text(encoding="utf-8")


@pytest.mark.parametrize("absent", ["ninja", "clang++"])
def test_generic_lint_is_silent_without_ninja_or_clang(
    tmp_path: Path, absent: str
) -> None:
    """The generic line configures with -G Ninja and clang++; without either it cannot run."""
    repo = make_repo(tmp_path, "clean-cmake")
    present = tuple(name for name in _FAKE_TOOLS if name != absent)
    bin_dir, log = _fake_toolchain(tmp_path, present)

    r = _run_coarse(repo, env={"PATH": str(bin_dir)})

    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "", r.stdout
    assert not log.exists(), log.read_text(encoding="utf-8")


def test_generic_lint_is_silent_when_a_tool_fails_its_probe(tmp_path: Path) -> None:
    """A tool on PATH that fails `--version` (a broken shim) cannot run either."""
    repo = make_repo(tmp_path, "clean-cmake")
    bin_dir, log = _fake_toolchain(tmp_path, _FAKE_TOOLS)
    (bin_dir / "clang++").unlink()
    _ = make_executable(bin_dir / "clang++", "#!/bin/sh\nexit 1\n")

    r = _run_coarse(repo, env={"PATH": str(bin_dir)})

    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "", r.stdout
    assert not log.exists(), log.read_text(encoding="utf-8")


def test_generic_lint_runs_when_its_tools_answer(tmp_path: Path) -> None:
    """Companion: with every tool answering its probe the line does run and is reported."""
    repo = make_repo(tmp_path, "clean-cmake")
    bin_dir, log = _fake_toolchain(tmp_path, _FAKE_TOOLS)

    r = _run_coarse(repo, env={"PATH": str(bin_dir)})

    assert r.returncode == 0, r.stderr
    assert "additionalContext" in r.stdout
    assert "cmake -S . -B build/gate" in log.read_text(encoding="utf-8")
