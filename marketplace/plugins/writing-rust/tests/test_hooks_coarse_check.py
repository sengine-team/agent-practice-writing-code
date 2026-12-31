"""Tests for coarse_check.sh (Stop advisory)."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from conftest import FIXTURES_DIR, PLUGIN_DIR, requires_cargo

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_GIT_TEMPLATE: Path | None = None


@pytest.fixture(scope="module", autouse=True)
def _git_template_fixture(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    global _GIT_TEMPLATE
    template = tmp_path_factory.mktemp("git-template")
    subprocess.run(["git", "init", "-q", "--template="], cwd=template, check=True)
    _GIT_TEMPLATE = template / ".git"
    try:
        yield
    finally:
        _GIT_TEMPLATE = None


_COARSE = PLUGIN_DIR / "hooks" / "common" / "coarse_check.sh"
_LEDGER = PLUGIN_DIR / "hooks" / "common" / "rust_touch_ledger.py"
_POST = PLUGIN_DIR / "hooks" / "common" / "post_edit.sh"
_GATE = PLUGIN_DIR / "skills" / "writing-rust" / "resolve_gate.sh"
_CLEAN = FIXTURES_DIR / "clean_crate"
_PEDANTIC = FIXTURES_DIR / "pedantic_only_crate"


def _run_coarse(
    repo: Path,
    *,
    env: dict[str, str] | None = None,
    event: dict[str, str] | None = None,
    record_touch: bool = True,
) -> subprocess.CompletedProcess[str]:
    e = os.environ.copy()
    e["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_DIR)
    e["WRITING_RUST_HOOK_HOST"] = "claude"
    e["WRITING_RUST_TOUCH_STATE_DIR"] = str(repo.parent / "touch-state")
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


def test_without_rust_touch_skips_resolver(tmp_path: Path) -> None:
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
        env={"WRITING_RUST_GATE_RESOLVER": str(resolver)},
        record_touch=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert not resolver_log.exists()


def test_rust_touch_is_consumed_after_one_stop(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, lint_body='@echo "LINT_ERROR"; exit 1')
    _opt_in(repo)

    first = _run_coarse(repo)
    second = _run_coarse(repo, record_touch=False)

    assert "LINT_ERROR" in first.stdout
    assert second.stdout == ""


def test_session_runs_once_only_after_rust_edit(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, lint_body="@true")
    target = repo / "module.rs"
    target.write_text("pub fn f() {}\n", encoding="utf-8")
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
        "WRITING_RUST_HOOK_HOST": "claude",
        "WRITING_RUST_TOUCH_STATE_DIR": str(state),
        "WRITING_RUST_GATE_RESOLVER": str(resolver),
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
    target = project / "pkg" / "module.rs"
    target.parent.mkdir(parents=True)
    target.write_text("pub fn f() {}\n", encoding="utf-8")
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
        "WRITING_RUST_HOOK_HOST": "claude",
        "WRITING_RUST_TOUCH_STATE_DIR": str(state),
        "WRITING_RUST_GATE_RESOLVER": str(resolver),
    }
    if git_failure:
        failing_git = tmp_path / "dubious-git.sh"
        failing_git.write_text("#!/usr/bin/env bash\nexit 128\n", encoding="utf-8")
        failing_git.chmod(0o755)
        env["WRITING_RUST_GIT"] = str(failing_git)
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
    target = second_repo / "module.rs"
    target.write_text("pub fn f() {}\n", encoding="utf-8")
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
        "WRITING_RUST_HOOK_HOST": "claude",
        "WRITING_RUST_TOUCH_STATE_DIR": str(state),
        "WRITING_RUST_GATE_RESOLVER": str(resolver),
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
    target = external_dir / "module.rs"
    target.write_text("pub fn f() {}\n", encoding="utf-8")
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
        "WRITING_RUST_HOOK_HOST": "claude",
        "WRITING_RUST_TOUCH_STATE_DIR": str(state),
        "WRITING_RUST_GATE_RESOLVER": str(resolver),
        "WRITING_RUST_GIT": str(failing_git),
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
    target = target_dir / 'target with "quotes"\nand newline.rs'
    target.write_text("pub fn f() {}\n", encoding="utf-8")
    link = project / "linked module.rs"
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
        "WRITING_RUST_HOOK_HOST": "claude",
        "WRITING_RUST_TOUCH_STATE_DIR": str(state),
        "WRITING_RUST_GATE_RESOLVER": str(resolver),
        "WRITING_RUST_GIT": str(failing_git),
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
    target = literal_tilde / "literal module.rs"
    target.write_text("pub fn f() {}\n", encoding="utf-8")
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
        "WRITING_RUST_HOOK_HOST": "claude",
        "WRITING_RUST_TOUCH_STATE_DIR": str(state),
        "WRITING_RUST_GATE_RESOLVER": str(resolver),
    }
    session = {"session_id": "literal-tilde-session"}
    post = subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps(
            {**session, "tool_input": {"file_path": "~/literal module.rs"}}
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
    target = external / "module.rs"
    target.write_text("pub fn f() {}\n", encoding="utf-8")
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
        "WRITING_RUST_HOOK_HOST": "claude",
        "WRITING_RUST_TOUCH_STATE_DIR": str(state),
        "WRITING_RUST_GATE_RESOLVER": str(resolver),
        "WRITING_RUST_GIT": str(failing_git),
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


def test_non_rust_edit_never_reaches_resolver(tmp_path: Path) -> None:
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
        "WRITING_RUST_HOOK_HOST": "claude",
        "WRITING_RUST_TOUCH_STATE_DIR": str(tmp_path / "touch-state"),
        "WRITING_RUST_GATE_RESOLVER": str(resolver),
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
    target = touched_repo / "module.rs"
    target.write_text("pub fn f() {}\n", encoding="utf-8")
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
        "WRITING_RUST_HOOK_HOST": "claude",
        "WRITING_RUST_TOUCH_STATE_DIR": str(state),
        "WRITING_RUST_GATE_RESOLVER": str(resolver),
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
        "WRITING_RUST_HOOK_HOST": "claude",
        "WRITING_RUST_TOUCH_STATE_DIR": str(tmp_path / "touch-state"),
        "WRITING_RUST_GATE_RESOLVER": str(resolver),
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
        env["WRITING_RUST_TOUCH_LEDGER"] = str(tmp_path / "missing-ledger.py")
    elif failure == "unusable-state":
        unusable = tmp_path / "state-is-file"
        unusable.write_text("blocked\n", encoding="utf-8")
        env["WRITING_RUST_TOUCH_STATE_DIR"] = str(unusable)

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
        env={"WRITING_RUST_GATE_RESOLVER": str(resolver)},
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
            "WRITING_RUST_GATE_RESOLVER": str(resolver),
            "WRITING_RUST_TOUCH_LEDGER": str(tmp_path / "missing-ledger.py"),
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
            "WRITING_RUST_GATE_RESOLVER": str(resolver),
            "WRITING_RUST_TOUCH_STATE_DIR": str(unusable_state),
        },
        record_touch=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert not resolver_log.exists()


def _init_git(repo: Path) -> None:
    if _GIT_TEMPLATE is not None:
        shutil.copytree(_GIT_TEMPLATE, repo / ".git")
    else:
        subprocess.run(["git", "init", "-q", "--template="], cwd=repo, check=True)


def _opt_in(repo: Path) -> None:
    marker = repo / ".claude" / "writing-rust-gate.local"
    marker.parent.mkdir(parents=True)
    marker.write_text("")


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


def test_bare_lint_inert_when_cargo_not_on_path(tmp_path: Path) -> None:
    """No Makefile and no [lints.clippy] table -> rung 3 (bare cargo clippy).

    Without cargo on PATH the resolved lint line cannot run; the Stop
    advisory must stay silent rather than report a spawn failure as a lint
    finding.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "README").write_text("x\n", encoding="utf-8")
    _init_git(repo)
    _opt_in(repo)
    # Build a minimal PATH explicitly. Arch now ships cargo in /usr/bin, so
    # using the system-bin path no longer tests an unavailable cargo runner.
    bin_dir = tmp_path / "no-cargo-bin"
    bin_dir.mkdir()
    for command in ("bash", "cat", "dirname", "git", "grep", "head", "python3", "sed"):
        executable = shutil.which(command)
        assert executable is not None
        (bin_dir / command).symlink_to(executable)
    env = {"PATH": str(bin_dir)}
    resolved = subprocess.run(
        ["bash", str(_GATE), str(repo)],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **env},
    )
    assert resolved.returncode == 0, resolved.stderr
    assert "lint: cargo clippy" in resolved.stdout

    r = _run_coarse(repo, env=env)
    assert r.returncode == 0
    assert r.stdout.strip() == ""
    assert "additionalContext" not in r.stdout


def test_available_lint_errors_advisory(tmp_path: Path) -> None:
    """When the resolved checker runs and reports findings -> advisory JSON.

    Uses a Makefile so this does not depend on a real cargo/clippy install;
    the availability path for a bare ``cargo`` line is covered separately.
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
    marker = repo / ".claude" / "writing-rust-gate.local"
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


def _make_crate_repo(tmp_path: Path, fixture: Path) -> Path:
    """Copy a fixture crate into a fresh, opted-in git repo under tmp_path."""
    repo = tmp_path / "repo"
    shutil.copytree(
        fixture, repo, ignore=shutil.ignore_patterns("target", "Cargo.lock")
    )
    _init_git(repo)
    _opt_in(repo)
    return repo


@requires_cargo
def test_end_to_end_clean_crate_is_silent(tmp_path: Path) -> None:
    repo = _make_crate_repo(tmp_path, _CLEAN)
    r = _run_coarse(repo)
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert r.stdout.strip() == ""


@requires_cargo
def test_end_to_end_pedantic_finding_is_advisory(tmp_path: Path) -> None:
    repo = _make_crate_repo(tmp_path, _PEDANTIC)
    r = _run_coarse(repo)
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert "additionalContext" in r.stdout
    payload = json.loads(r.stdout)
    assert payload["hookSpecificOutput"]["hookEventName"] == "Stop"
    ctx = payload["hookSpecificOutput"]["additionalContext"]
    assert "clippy" in ctx.lower()
