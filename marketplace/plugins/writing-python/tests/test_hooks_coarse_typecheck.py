"""Tests for coarse_typecheck.sh (Stop advisory)."""

from __future__ import annotations

import json
import os
import shlex
import stat
import subprocess
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

_COARSE = PLUGIN_DIR / "hooks" / "common" / "coarse_typecheck.sh"
_CODEX = PLUGIN_DIR / "hooks" / "common" / "codex_coarse_typecheck.sh"
_GROK = PLUGIN_DIR / "hooks" / "common" / "grok_coarse_typecheck.sh"
_LEDGER = PLUGIN_DIR / "hooks" / "common" / "python_touch_ledger.py"
_POST = PLUGIN_DIR / "hooks" / "common" / "post_edit.sh"
_CODEX_POST = PLUGIN_DIR / "hooks" / "common" / "codex_post_edit.sh"
_GROK_POST = PLUGIN_DIR / "hooks" / "common" / "grok_post_edit.sh"


def _run_coarse(
    repo: Path,
    *,
    env: dict[str, str] | None = None,
    script: Path = _COARSE,
    event: dict[str, str] | None = None,
    record_touch: bool = True,
) -> subprocess.CompletedProcess[str]:
    e = os.environ.copy()
    e["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_DIR)
    host = "codex" if script == _CODEX else "grok" if script == _GROK else "claude"
    e["WRITING_PYTHON_HOOK_HOST"] = host
    e["WRITING_PYTHON_TOUCH_STATE_DIR"] = str(repo.parent / "touch-state")
    if env:
        e.update(env)
    hook_event = (
        event
        if event is not None
        else (
            {"sessionId": "test-session"}
            if host == "grok"
            else {"session_id": "test-session"}
        )
    )
    if record_touch and script in {_COARSE, _CODEX, _GROK}:
        subprocess.run(
            ["python3", str(_LEDGER), "record", str(repo)],
            input=json.dumps(hook_event),
            text=True,
            env=e,
            check=True,
        )
    return subprocess.run(
        ["bash", str(script)],
        input=json.dumps(hook_event),
        capture_output=True,
        text=True,
        env=e,
        cwd=repo,
    )


def test_without_python_touch_skips_resolver(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body='@echo "SHOULD_NOT_RUN"; exit 1')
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
        env={"WRITING_PYTHON_GATE_RESOLVER": str(resolver)},
        record_touch=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert not resolver_log.exists()


def test_python_touch_is_consumed_after_one_stop(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body='@echo "TYPE_ERROR"; exit 1')
    _opt_in(repo)

    first = _run_coarse(repo)
    second = _run_coarse(repo, record_touch=False)

    assert "TYPE_ERROR" in first.stdout
    assert second.stdout == ""


@pytest.mark.parametrize(
    ("host", "post_script", "stop_script"),
    [
        ("claude", _POST, _COARSE),
        ("codex", _CODEX_POST, _CODEX),
        ("grok", _GROK_POST, _GROK),
    ],
)
def test_host_session_runs_once_only_after_python_edit(
    tmp_path: Path, host: str, post_script: Path, stop_script: Path
) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@true")
    target = repo / "module.py"
    target.write_text("x = 1\n", encoding="utf-8")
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
        f"printf 'typecheck: bash %s\\n' {shlex.quote(str(recipe))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    if host == "grok":
        post_event = {
            "sessionId": "shared-session",
            "toolInput": {"path": str(target)},
        }
        stop_event = {"sessionId": "shared-session"}
    else:
        post_event = {
            "session_id": "shared-session",
            "tool_input": {"file_path": str(target)},
        }
        stop_event = {"session_id": "shared-session"}
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_PYTHON_HOOK_HOST": host,
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(state),
        "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
    }

    post = subprocess.run(
        ["bash", str(post_script)],
        input=json.dumps(post_event),
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
    )
    _opt_in(repo)
    first = subprocess.run(
        ["bash", str(stop_script)],
        input=json.dumps(stop_event),
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
    )
    second = subprocess.run(
        ["bash", str(stop_script)],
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
    target = project / "pkg" / "module.py"
    target.parent.mkdir(parents=True)
    target.write_text("x = 1\n", encoding="utf-8")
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
        f"#!/usr/bin/env bash\nprintf 'typecheck: bash %s\\n' {shlex.quote(str(recipe))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_PYTHON_HOOK_HOST": "claude",
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(state),
        "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
    }
    if git_failure:
        failing_git = tmp_path / "dubious-git.sh"
        failing_git.write_text("#!/usr/bin/env bash\nexit 128\n", encoding="utf-8")
        failing_git.chmod(0o755)
        env["WRITING_PYTHON_GIT"] = str(failing_git)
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
    first_repo = _makefile_repo(first_parent, typecheck_body="@true")
    second_repo = _makefile_repo(second_parent, typecheck_body="@true")
    target = second_repo / "module.py"
    target.write_text("x = 1\n", encoding="utf-8")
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
        f"#!/usr/bin/env bash\nprintf 'typecheck: bash %s\\n' {shlex.quote(str(recipe))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_PYTHON_HOOK_HOST": "claude",
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(state),
        "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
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
    project = _makefile_repo(tmp_path, typecheck_body="@true")
    external_dir = tmp_path / "project-prefix-collision"
    external_dir.mkdir()
    target = external_dir / "module.py"
    target.write_text("x = 1\n", encoding="utf-8")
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
        "WRITING_PYTHON_HOOK_HOST": "claude",
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(state),
        "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
        "WRITING_PYTHON_GIT": str(failing_git),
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
    project = _makefile_repo(tmp_path, typecheck_body="@true")
    target_dir = tmp_path / "external" if external_target else project / "pkg"
    target_dir.mkdir()
    target = target_dir / 'target with "quotes"\nand newline.py'
    target.write_text("x = 1\n", encoding="utf-8")
    link = project / "linked module.py"
    link.symlink_to(target)
    state = tmp_path / "touch-state"
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n"
        "printf 'typecheck: true\\n'\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    failing_git = tmp_path / "failing-git.sh"
    failing_git.write_text("#!/usr/bin/env bash\nexit 128\n", encoding="utf-8")
    failing_git.chmod(0o755)
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_PYTHON_HOOK_HOST": "claude",
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(state),
        "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
        "WRITING_PYTHON_GIT": str(failing_git),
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
    project = _makefile_repo(tmp_path, typecheck_body="@true")
    literal_tilde = project / "~"
    literal_tilde.mkdir()
    target = literal_tilde / "literal module.py"
    target.write_text("x = 1\n", encoding="utf-8")
    state = tmp_path / "touch-state"
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n"
        "printf 'typecheck: true\\n'\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_PYTHON_HOOK_HOST": "claude",
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(state),
        "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
    }
    session = {"session_id": "literal-tilde-session"}
    post = subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps(
            {**session, "tool_input": {"file_path": "~/literal module.py"}}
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
    project = _makefile_repo(tmp_path, typecheck_body="@true")
    external = tmp_path / "external-nonzero-git"
    external.mkdir()
    target = external / "module.py"
    target.write_text("x = 1\n", encoding="utf-8")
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
        "WRITING_PYTHON_HOOK_HOST": "claude",
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(state),
        "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
        "WRITING_PYTHON_GIT": str(failing_git),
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


@pytest.mark.parametrize(
    ("host", "post_script", "stop_script"),
    [
        ("claude", _POST, _COARSE),
        ("codex", _CODEX_POST, _CODEX),
        ("grok", _GROK_POST, _GROK),
    ],
)
def test_non_python_edit_never_reaches_resolver(
    tmp_path: Path, host: str, post_script: Path, stop_script: Path
) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@true")
    target = repo / "notes.md"
    target.write_text("notes\n", encoding="utf-8")
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(resolver_log))}\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    if host == "grok":
        post_event = {"sessionId": "session", "toolInput": {"path": str(target)}}
        stop_event = {"sessionId": "session"}
    else:
        post_event = {
            "session_id": "session",
            "tool_input": {"file_path": str(target)},
        }
        stop_event = {"session_id": "session"}
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_PYTHON_HOOK_HOST": host,
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(tmp_path / "touch-state"),
        "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
    }
    subprocess.run(
        ["bash", str(post_script)],
        input=json.dumps(post_event),
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
        check=True,
    )
    _opt_in(repo)

    stop = subprocess.run(
        ["bash", str(stop_script)],
        input=json.dumps(stop_event),
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
    )

    assert stop.returncode == 0
    assert stop.stdout == ""
    assert not resolver_log.exists()


def _native_event(host: str, session: str) -> dict[str, str]:
    return {"sessionId": session} if host == "grok" else {"session_id": session}


def _native_post_event(host: str, session: str, target: Path) -> dict[str, object]:
    if host == "grok":
        return {"sessionId": session, "toolInput": {"path": str(target)}}
    return {
        "session_id": session,
        "tool_input": {"file_path": str(target)},
    }


@pytest.mark.parametrize(
    ("host", "post_script", "stop_script"),
    [
        ("claude", _POST, _COARSE),
        ("codex", _CODEX_POST, _CODEX),
        ("grok", _GROK_POST, _GROK),
    ],
)
@pytest.mark.parametrize("mismatch", ["session", "repo", "host"])
def test_host_adapter_rejects_mismatched_touch_marker(
    tmp_path: Path,
    host: str,
    post_script: Path,
    stop_script: Path,
    mismatch: str,
) -> None:
    touched_repo = _makefile_repo(tmp_path, typecheck_body="@true")
    stop_repo = touched_repo
    target = touched_repo / "module.py"
    target.write_text("x = 1\n", encoding="utf-8")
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
        "WRITING_PYTHON_HOOK_HOST": host,
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(state),
        "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
    }
    env.pop("GROK_SESSION_ID", None)
    session = "touch-session"
    stop_session = session
    if mismatch == "host":
        other_host = "codex" if host != "codex" else "claude"
        record_env = {**env, "WRITING_PYTHON_HOOK_HOST": other_host}
        subprocess.run(
            ["python3", str(_LEDGER), "record", str(touched_repo)],
            input=json.dumps(_native_event(other_host, session)),
            text=True,
            env=record_env,
            check=True,
        )
    else:
        subprocess.run(
            ["bash", str(post_script)],
            input=json.dumps(_native_post_event(host, session, target)),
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
            stop_repo = _makefile_repo(other_parent, typecheck_body="@true")
    _opt_in(stop_repo)

    result = subprocess.run(
        ["bash", str(stop_script)],
        input=json.dumps(_native_event(host, stop_session)),
        capture_output=True,
        text=True,
        cwd=stop_repo,
        env=env,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert not resolver_log.exists()


@pytest.mark.parametrize(
    ("host", "stop_script"),
    [("claude", _COARSE), ("codex", _CODEX), ("grok", _GROK)],
)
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
def test_host_adapter_fails_open_before_resolver(
    tmp_path: Path,
    host: str,
    stop_script: Path,
    failure: str,
    stdin_text: str,
) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@true")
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
        "WRITING_PYTHON_HOOK_HOST": host,
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(tmp_path / "touch-state"),
        "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
    }
    env.pop("GROK_SESSION_ID", None)
    if failure in {"empty-session", "non-string-session"}:
        field = "sessionId" if host == "grok" else "session_id"
        value: object = "" if failure == "empty-session" else 42
        stdin_text = json.dumps({field: value})
    if host == "grok" and failure in {"missing-helper", "unusable-state"}:
        stdin_text = '{"sessionId":"session"}'
    if failure == "missing-helper":
        subprocess.run(
            ["python3", str(_LEDGER), "record", str(repo)],
            input=stdin_text,
            text=True,
            env=env,
            check=True,
        )
        env["WRITING_PYTHON_TOUCH_LEDGER"] = str(tmp_path / "missing-ledger.py")
    elif failure == "unusable-state":
        unusable = tmp_path / "state-is-file"
        unusable.write_text("blocked\n", encoding="utf-8")
        env["WRITING_PYTHON_TOUCH_STATE_DIR"] = str(unusable)

    result = subprocess.run(
        ["bash", str(stop_script)],
        input=stdin_text,
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert not resolver_log.exists()


@pytest.mark.parametrize(("host", "stop_script"), [("codex", _CODEX), ("grok", _GROK)])
def test_stop_adapter_forwards_exact_native_stdin(
    tmp_path: Path, host: str, stop_script: Path
) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@true")
    captured = tmp_path / "captured.bin"
    child = tmp_path / "capture-coarse.sh"
    child_output = json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "Stop",
                "additionalContext": "CAPTURED",
            }
        }
    )
    child.write_text(
        "#!/usr/bin/env bash\n"
        f"cat > {shlex.quote(str(captured))}\n"
        f"printf '%s' {shlex.quote(child_output)}\n",
        encoding="utf-8",
    )
    child.chmod(0o755)
    native = (
        b'{"sessionId":"grok-session","extra":"value"}\n \n'
        if host == "grok"
        else b'{"session_id":"codex-session","extra":"value"}\n \n'
    )
    env = {
        **os.environ,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_PYTHON_COARSE_BODY": str(child),
    }

    result = subprocess.run(
        ["bash", str(stop_script)],
        input=native,
        capture_output=True,
        cwd=repo,
        env=env,
    )

    assert result.returncode == 0
    assert captured.read_bytes() == native
    if host == "codex":
        assert json.loads(result.stdout) == {"systemMessage": "CAPTURED"}
    else:
        assert json.loads(result.stdout) == json.loads(child_output)


@pytest.mark.parametrize("event", [{}, {"session_id": ""}])
def test_missing_session_is_silent_before_resolver(
    tmp_path: Path, event: dict[str, str]
) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@true")
    _opt_in(repo)
    resolver = tmp_path / "resolver.sh"
    resolver.write_text("#!/usr/bin/env bash\nexit 99\n", encoding="utf-8")
    resolver.chmod(0o755)

    result = _run_coarse(
        repo,
        event=event,
        env={"WRITING_PYTHON_GATE_RESOLVER": str(resolver)},
        record_touch=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""


def test_unavailable_ledger_is_silent_before_resolver(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@true")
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
            "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
            "WRITING_PYTHON_TOUCH_LEDGER": str(tmp_path / "missing-ledger.py"),
        },
        record_touch=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert not resolver_log.exists()


def test_unusable_state_location_is_silent_before_resolver(tmp_path: Path) -> None:
    repo = _makefile_repo(tmp_path, typecheck_body="@true")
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
            "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
            "WRITING_PYTHON_TOUCH_STATE_DIR": str(unusable_state),
        },
        record_touch=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert not resolver_log.exists()


def _init_git(repo: Path) -> None:
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "i"],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _opt_in(repo: Path) -> None:
    marker = repo / ".claude" / "writing-python-gate.local"
    marker.parent.mkdir(parents=True)
    marker.write_text("")


def _makefile_repo(tmp_path: Path, *, typecheck_body: str) -> Path:
    """Repo with lint/typecheck/test so resolve_gate picks makefile branch."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "Makefile").write_text(
        f"lint:\n\t@true\ntypecheck:\n\t{typecheck_body}\ntest:\n\t@true\n",
        encoding="utf-8",
    )
    _init_git(repo)
    return repo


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
