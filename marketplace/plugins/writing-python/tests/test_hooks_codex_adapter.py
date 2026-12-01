"""Tests for Codex PostToolUse path extraction → post_edit adapter."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import stat
import subprocess
import tomllib
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR, TESTS_DIR

if TYPE_CHECKING:
    from pathlib import Path

_CODEX = PLUGIN_DIR / "hooks" / "common" / "codex_post_edit.sh"
_CODEX_STOP = PLUGIN_DIR / "hooks" / "common" / "codex_coarse_typecheck.sh"
_SHARED_POST = PLUGIN_DIR / "hooks" / "common" / "post_edit.sh"
_INSTALL = PLUGIN_DIR / "hooks" / "codex" / "install_codex_hooks.sh"
_LEDGER = PLUGIN_DIR / "hooks" / "common" / "python_touch_ledger.py"
_FIXTURE = TESTS_DIR / "fixtures" / "hook_projects" / "with_ruff"


def _run_codex(
    stdin_obj: dict,  # type: ignore[type-arg]
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return _run_codex_raw(json.dumps(stdin_obj), cwd=cwd, env=env)


def _run_codex_raw(
    stdin_text: str,
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    process_env = os.environ.copy()
    process_env["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_DIR)
    if env:
        process_env.update(env)
    return subprocess.run(
        ["bash", str(_CODEX)],
        input=stdin_text,
        capture_output=True,
        text=True,
        env=process_env,
        cwd=cwd,
    )


def _make_opt_in_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    shutil.copytree(_FIXTURE, repo)
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "i"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    marker = repo / ".claude" / "writing-python-gate.local"
    marker.parent.mkdir(parents=True)
    marker.write_text("")
    return repo


def test_extracts_apply_patch_update_file_and_advises(tmp_path: Path) -> None:
    repo = _make_opt_in_repo(tmp_path)
    bad = repo / "bad_f401.py"
    patch = (
        f"*** Begin Patch\n*** Update File: {bad}\n"
        "@@\n-import json\n+import json\n x = 1\n*** End Patch\n"
    )
    r = _run_codex(
        {
            "tool_name": "apply_patch",
            "tool_input": {"patch": patch},
        },
        cwd=repo,
    )
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    payload = json.loads(r.stdout)
    assert set(payload) == {"systemMessage"}
    assert "F401" in payload["systemMessage"] or "json" in payload["systemMessage"]
    assert "hookSpecificOutput" not in payload


def test_extracts_add_file_header(tmp_path: Path) -> None:
    repo = _make_opt_in_repo(tmp_path)
    target = repo / "new_mod.py"
    target.write_text("import sys\nimport os\nx=1\n", encoding="utf-8")
    patch = f"*** Add File: {target}\n+import sys\n"
    r = _run_codex({"tool_input": {"patch": patch}}, cwd=repo)
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    # style autofix should rewrite and notify
    payload = json.loads(r.stdout)
    assert set(payload) == {"systemMessage"}
    assert (
        "Applied style autofix" in payload["systemMessage"]
        or "format" in payload["systemMessage"].lower()
    )
    assert "hookSpecificOutput" not in payload
    text = target.read_text(encoding="utf-8")
    assert "x = 1" in text
    assert text.index("import os") < text.index("import sys")


def test_non_py_patch_silent(tmp_path: Path) -> None:
    repo = _make_opt_in_repo(tmp_path)
    md = repo / "notes.md"
    md.write_text("hi\n", encoding="utf-8")
    patch = f"*** Update File: {md}\n+hi\n"
    r = _run_codex({"tool_input": {"patch": patch}}, cwd=repo)
    assert r.returncode == 0
    assert r.stdout.strip() == ""


def _stop_gate_env(tmp_path: Path) -> tuple[dict[str, str], Path]:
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
    return {
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(tmp_path / "touch-state"),
        "WRITING_PYTHON_TOUCH_CONTROL_DIR": str(tmp_path / "touch-control"),
        "WRITING_PYTHON_GATE_RESOLVER": str(resolver),
    }, recipe_log


def _run_codex_stop(
    repo: Path, event: dict[str, str], env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(_CODEX_STOP)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        cwd=repo,
        env={**os.environ, "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR), **env},
    )


def test_delete_python_patch_records_stop_without_running_post_body(
    tmp_path: Path,
) -> None:
    repo = _make_opt_in_repo(tmp_path)
    target = repo / "deleted.py"
    target.write_text("x = 1\n", encoding="utf-8")
    target.unlink()
    env, recipe_log = _stop_gate_env(tmp_path)
    child_log = tmp_path / "post-child.log"
    child = tmp_path / "post-child.sh"
    child.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(child_log))}\n",
        encoding="utf-8",
    )
    child.chmod(0o755)
    session = {"session_id": "delete-session"}

    post = _run_codex(
        {
            **session,
            "tool_input": {"patch": f"*** Delete File: {target}\n"},
        },
        cwd=repo,
        env={**env, "WRITING_PYTHON_POST_BODY": str(child)},
    )
    stop = _run_codex_stop(repo, session, env)
    second = _run_codex_stop(repo, session, env)

    assert post.returncode == stop.returncode == second.returncode == 0
    assert not child_log.exists()
    assert recipe_log.read_text(encoding="utf-8") == "called"


def test_move_python_patch_processes_only_existing_destination_and_enables_stop(
    tmp_path: Path,
) -> None:
    repo = _make_opt_in_repo(tmp_path)
    source = repo / "source.py"
    destination = repo / "destination.py"
    source.write_text("x = 1\n", encoding="utf-8")
    source.rename(destination)
    env, recipe_log = _stop_gate_env(tmp_path)
    payload_log = tmp_path / "payloads.jsonl"
    child = tmp_path / "capture-and-post.sh"
    child.write_text(
        "#!/usr/bin/env bash\n"
        'payload="$(cat)"\n'
        f"printf '%s\\n' \"$payload\" >> {shlex.quote(str(payload_log))}\n"
        f"printf '%s' \"$payload\" | bash {shlex.quote(str(_SHARED_POST))}\n",
        encoding="utf-8",
    )
    child.chmod(0o755)
    session = {"session_id": "move-session"}
    patch = f"*** Update File: {source}\n*** Move to: {destination}\n"

    post = _run_codex(
        {**session, "tool_input": {"patch": patch}},
        cwd=repo,
        env={**env, "WRITING_PYTHON_POST_BODY": str(child)},
    )
    stop = _run_codex_stop(repo, session, env)

    payloads = [
        json.loads(line)
        for line in payload_log.read_text(encoding="utf-8").splitlines()
    ]
    assert post.returncode == stop.returncode == 0
    assert [payload["tool_input"]["file_path"] for payload in payloads] == [
        str(destination.resolve())
    ]
    assert recipe_log.read_text(encoding="utf-8") == "called"


def test_move_python_to_non_python_records_source_without_post_child(
    tmp_path: Path,
) -> None:
    repo = _make_opt_in_repo(tmp_path)
    source = repo / "source.py"
    destination = repo / "destination.txt"
    source.write_text("x = 1\n", encoding="utf-8")
    source.rename(destination)
    env, recipe_log = _stop_gate_env(tmp_path)
    child_log = tmp_path / "post-child.log"
    child = tmp_path / "post-child.sh"
    child.write_text(
        f"#!/usr/bin/env bash\nprintf called > {shlex.quote(str(child_log))}\n",
        encoding="utf-8",
    )
    child.chmod(0o755)
    session = {"session_id": "move-to-non-python"}
    patch = f"*** Update File: {source}\n*** Move to: {destination}\n"

    post = _run_codex(
        {**session, "tool_input": {"patch": patch}},
        cwd=repo,
        env={**env, "WRITING_PYTHON_POST_BODY": str(child)},
    )
    stop = _run_codex_stop(repo, session, env)
    second = _run_codex_stop(repo, session, env)

    assert post.returncode == stop.returncode == second.returncode == 0
    assert not child_log.exists()
    assert recipe_log.read_text(encoding="utf-8") == "called"


def test_removed_paths_outside_the_hook_repository_are_not_recorded(
    tmp_path: Path,
) -> None:
    """A deletion is charged only to the repository the hook is running in.

    Before 2026-08-27 the adapter recorded against whatever repository git
    resolved the removed path to, including one the session never touched.
    See docs/architecture/shared-hook-layer.md.
    """
    cwd_parent = tmp_path / "cwd-parent"
    first_parent = tmp_path / "first-parent"
    cwd_parent.mkdir()
    first_parent.mkdir()
    cwd_repo = _make_opt_in_repo(cwd_parent)
    first_repo = _make_opt_in_repo(first_parent)
    outsider = first_repo / "outsider.py"
    outsider.write_text("x = 1\n", encoding="utf-8")
    outsider.unlink()
    env, recipe_log = _stop_gate_env(tmp_path)
    session = {"session_id": "outside-repository-delete"}
    patch = f"*** Delete File: {outsider}\n"

    post = _run_codex(
        {**session, "tool_input": {"patch": patch}}, cwd=cwd_repo, env=env
    )
    first_stop = _run_codex_stop(first_repo, session, env)

    assert post.returncode == first_stop.returncode == 0
    assert not recipe_log.exists()


def test_removed_paths_inside_the_hook_repository_are_recorded(
    tmp_path: Path,
) -> None:
    repo = _make_opt_in_repo(tmp_path)
    target = repo / 'nested "quoted".py'
    target.write_text("x = 1\n", encoding="utf-8")
    target.unlink()
    env, recipe_log = _stop_gate_env(tmp_path)
    session = {"session_id": "inside-repository-delete"}
    patch = f"*** Delete File: {target}\n"

    post = _run_codex({**session, "tool_input": {"patch": patch}}, cwd=repo, env=env)
    stop = _run_codex_stop(repo, session, env)

    assert post.returncode == stop.returncode == 0
    assert recipe_log.read_text(encoding="utf-8") == "called"


def test_removed_path_with_vanished_parents_anchors_to_nearest_existing_dir(
    tmp_path: Path,
) -> None:
    repo = _make_opt_in_repo(tmp_path)
    gone = repo / "a" / "b" / "c" / "leaf.py"
    gone.parent.mkdir(parents=True)
    gone.write_text("x = 1\n", encoding="utf-8")
    # a/ survives; only a/b/ and below vanish, so the nearest surviving
    # ancestor is a/, not the repo root -- a boundary bug that stops one
    # level too early (a/b, nonexistent) or overshoots to the repo root
    # both diverge from the correct answer.
    shutil.rmtree(repo / "a" / "b")
    session = {"session_id": "vanished-parents-delete"}
    patch = f"*** Delete File: {gone}\n"
    env = {
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(tmp_path / "touch-state"),
        "WRITING_PYTHON_TOUCH_CONTROL_DIR": str(tmp_path / "touch-control"),
    }

    post = _run_codex({**session, "tool_input": {"patch": patch}}, cwd=repo, env=env)
    consumed = subprocess.run(
        ["python3", str(_LEDGER), "consume", str(repo)],
        input=json.dumps(session),
        capture_output=True,
        text=True,
        env={**os.environ, "WRITING_PYTHON_HOOK_HOST": "codex", **env},
    )

    assert post.returncode == 0, f"stderr={post.stderr!r} stdout={post.stdout!r}"
    assert consumed.returncode == 0, f"stderr={consumed.stderr!r}"
    assert consumed.stdout.strip() == str((repo / "a").resolve())


def test_duplicate_removed_paths_in_one_repo_leave_one_effective_marker(
    tmp_path: Path,
) -> None:
    repo = _make_opt_in_repo(tmp_path)
    first = repo / "first.py"
    second = repo / "second.py"
    first.write_text("x = 1\n", encoding="utf-8")
    second.write_text("x = 2\n", encoding="utf-8")
    first.unlink()
    second.unlink()
    env, recipe_log = _stop_gate_env(tmp_path)
    session = {"session_id": "duplicate-repo-delete"}
    patch = (
        f"*** Delete File: {first}\n"
        f"*** Delete File: {second}\n"
        f"*** Delete File: {first}\n"
    )

    post = _run_codex({**session, "tool_input": {"patch": patch}}, cwd=repo, env=env)
    first_stop = _run_codex_stop(repo, session, env)
    second_stop = _run_codex_stop(repo, session, env)

    assert post.returncode == first_stop.returncode == second_stop.returncode == 0
    assert recipe_log.read_text(encoding="utf-8") == "called"


def test_shared_post_payload_preserves_session_id(tmp_path: Path) -> None:
    target = tmp_path / "module.py"
    target.write_text("x = 1\n", encoding="utf-8")
    captured = tmp_path / "captured.json"
    child = tmp_path / "capture.sh"
    child.write_text(
        f"#!/usr/bin/env bash\ncat > {shlex.quote(str(captured))}\n",
        encoding="utf-8",
    )
    child.chmod(0o755)

    result = _run_codex(
        {"session_id": "codex-session", "tool_input": {"file_path": str(target)}},
        cwd=tmp_path,
        env={"WRITING_PYTHON_POST_BODY": str(child)},
    )

    assert result.returncode == 0
    assert (
        json.loads(captured.read_text(encoding="utf-8"))["session_id"]
        == "codex-session"
    )


@pytest.mark.parametrize(
    "stdin_text",
    ["{", "", "   ", "{}", '{"tool_input": {}}'],
)
def test_invalid_or_empty_input_is_silent(stdin_text: str) -> None:
    result = _run_codex_raw(stdin_text)
    assert result.returncode == 0
    assert result.stdout == result.stderr == ""


def test_missing_post_body_is_silent(tmp_path: Path) -> None:
    target = tmp_path / "module.py"
    target.write_text("x = 1\n", encoding="utf-8")
    result = _run_codex(
        {"tool_input": {"file_path": str(target)}},
        cwd=tmp_path,
        env={"WRITING_PYTHON_POST_BODY": str(tmp_path / "missing-hook")},
    )
    assert result.returncode == 0
    assert result.stdout == result.stderr == ""


def test_direct_file_path_emits_system_message(tmp_path: Path) -> None:
    repo = _make_opt_in_repo(tmp_path)
    target = repo / "bad_f401.py"
    result = _run_codex(
        {"tool_input": {"file_path": str(target)}},
        cwd=repo,
    )
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert set(payload) == {"systemMessage"}
    assert "F401" in payload["systemMessage"] or "json" in payload["systemMessage"]
    assert "hookSpecificOutput" not in payload


def _fake_hook(tmp_path: Path, stdout: str, rc: int) -> Path:
    hook = tmp_path / "fake-hook.sh"
    hook.write_text(
        f"#!/usr/bin/env bash\nprintf '%s' {shlex.quote(stdout)}\nexit {rc}\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)
    return hook


def _logging_hook(tmp_path: Path, *, call_log: Path, context: str) -> Path:
    hook = tmp_path / "logging-hook.sh"
    child_output = json.dumps({"hookSpecificOutput": {"additionalContext": context}})
    hook.write_text(
        "#!/usr/bin/env bash\n"
        "cat >/dev/null\n"
        f"printf 'call\\n' >> {shlex.quote(str(call_log))}\n"
        f"printf '%s' {shlex.quote(child_output)}\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)
    return hook


def _capturing_hook(tmp_path: Path, *, call_log: Path, context: str) -> Path:
    hook = tmp_path / "capturing-hook.sh"
    program = (
        "import json,sys; "
        "value=json.load(sys.stdin); "
        "path=value['tool_input']['file_path']; "
        "stream=open(sys.argv[1], 'a', encoding='utf-8'); "
        "stream.write(json.dumps(path) + '\\n'); "
        "stream.close(); "
        "print(json.dumps({'hookSpecificOutput': {'additionalContext': sys.argv[2]}}))"
    )
    hook.write_text(
        "#!/usr/bin/env bash\n"
        f"python3 -c {shlex.quote(program)} "
        f"{shlex.quote(str(call_log))} {shlex.quote(context)}\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)
    return hook


def _context_hook(
    tmp_path: Path,
    *,
    call_log: Path,
    contexts: dict[str, str],
) -> Path:
    hook = tmp_path / "context-hook.sh"
    lines = [
        "#!/usr/bin/env bash",
        "set -eu",
        'payload="$(cat)"',
        f"printf 'call\\n' >> {shlex.quote(str(call_log))}",
        'case "$payload" in',
    ]
    for filename, context in contexts.items():
        child_output = json.dumps(
            {"hookSpecificOutput": {"additionalContext": context}}
        )
        lines.append(
            f"  *{shlex.quote(filename)}*) printf '%s' {shlex.quote(child_output)} ;;"
        )
    lines.extend(["  *) exit 8 ;;", "esac"])
    hook.write_text("\n".join(lines) + "\n", encoding="utf-8")
    hook.chmod(0o755)
    return hook


def test_duplicate_paths_call_child_once(tmp_path: Path) -> None:
    target = tmp_path / "same.py"
    target.write_text("x = 1\n", encoding="utf-8")
    call_log = tmp_path / "calls.log"
    child = _context_hook(
        tmp_path,
        call_log=call_log,
        contexts={target.name: "ONLY"},
    )
    patch = f"*** Update File: {target}\n*** Update File: {target}\n"
    result = _run_codex(
        {"tool_input": {"file_path": str(target), "patch": patch}},
        cwd=tmp_path,
        env={"WRITING_PYTHON_POST_BODY": str(child)},
    )
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"systemMessage": "ONLY"}
    assert call_log.read_text(encoding="utf-8").splitlines() == ["call"]


def test_distinct_paths_combine_child_contexts(tmp_path: Path) -> None:
    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    first.write_text("x = 1\n", encoding="utf-8")
    second.write_text("x = 2\n", encoding="utf-8")
    call_log = tmp_path / "calls.log"
    child = _context_hook(
        tmp_path,
        call_log=call_log,
        contexts={first.name: "FIRST", second.name: "SECOND"},
    )
    patch = f"*** Add File: {second}\n"
    result = _run_codex(
        {"tool_input": {"file_path": str(first), "patch": patch}},
        cwd=tmp_path,
        env={"WRITING_PYTHON_POST_BODY": str(child)},
    )
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"systemMessage": "FIRST\n\n---\n\nSECOND"}
    assert call_log.read_text(encoding="utf-8").splitlines() == ["call", "call"]


def test_newline_in_python_path_is_one_child_record(tmp_path: Path) -> None:
    target = tmp_path / "line\nbreak.py"
    target.write_text("x = 1\n", encoding="utf-8")
    call_log = tmp_path / "calls.log"
    child = _logging_hook(tmp_path, call_log=call_log, context="ONE")
    result = _run_codex(
        {"tool_input": {"file_path": str(target)}},
        cwd=tmp_path,
        env={"WRITING_PYTHON_POST_BODY": str(child)},
    )
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"systemMessage": "ONE"}
    assert call_log.read_text(encoding="utf-8").splitlines() == ["call"]


@pytest.mark.parametrize("filename", [" leading.py", '"leading.py'])
def test_direct_file_path_preserves_leading_characters(
    tmp_path: Path, filename: str
) -> None:
    target = tmp_path / filename
    target.write_text("x = 1\n", encoding="utf-8")
    call_log = tmp_path / "paths.jsonl"
    child = _capturing_hook(tmp_path, call_log=call_log, context="EXACT")
    result = _run_codex(
        {"tool_input": {"file_path": filename}},
        cwd=tmp_path,
        env={"WRITING_PYTHON_POST_BODY": str(child)},
    )
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"systemMessage": "EXACT"}
    captured = [
        json.loads(line) for line in call_log.read_text(encoding="utf-8").splitlines()
    ]
    assert captured == [str(target.resolve())]


def test_logical_nul_in_child_context_round_trips(tmp_path: Path) -> None:
    target = tmp_path / "module.py"
    target.write_text("x = 1\n", encoding="utf-8")
    context = "LEFT\u0000RIGHT"
    child_output = json.dumps({"hookSpecificOutput": {"additionalContext": context}})
    child = _fake_hook(tmp_path, child_output, 0)
    result = _run_codex(
        {"tool_input": {"file_path": str(target)}},
        cwd=tmp_path,
        env={"WRITING_PYTHON_POST_BODY": str(child)},
    )
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"systemMessage": context}
    assert "---" not in json.loads(result.stdout)["systemMessage"]


def test_large_child_context_does_not_use_process_argv(tmp_path: Path) -> None:
    target = tmp_path / "module.py"
    target.write_text("x = 1\n", encoding="utf-8")
    context = "X" * (300 * 1024)
    child_output = json.dumps({"hookSpecificOutput": {"additionalContext": context}})
    child = _fake_hook(tmp_path, child_output, 0)
    result = _run_codex(
        {"tool_input": {"file_path": str(target)}},
        cwd=tmp_path,
        env={"WRITING_PYTHON_POST_BODY": str(child)},
    )
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"systemMessage": context}


@pytest.mark.parametrize(("stdout", "rc"), [("{", 0), ("child failed", 9)])
def test_codex_post_child_failure_is_silent(
    tmp_path: Path, stdout: str, rc: int
) -> None:
    repo = _make_opt_in_repo(tmp_path)
    target = repo / "bad_f401.py"
    child = _fake_hook(tmp_path, stdout, rc)
    result = _run_codex(
        {"tool_input": {"file_path": str(target)}},
        cwd=repo,
        env={"WRITING_PYTHON_POST_BODY": str(child)},
    )
    assert result.returncode == 0
    assert result.stdout == result.stderr == ""


def test_codex_post_parser_failure_is_silent(tmp_path: Path) -> None:
    repo = _make_opt_in_repo(tmp_path)
    target = repo / "bad_f401.py"
    result = _run_codex(
        {"tool_input": {"file_path": str(target)}},
        cwd=repo,
        env={"WRITING_PYTHON_PYTHON": str(tmp_path / "missing-python")},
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


def test_codex_post_available_parser_failure_is_silent(tmp_path: Path) -> None:
    repo = _make_opt_in_repo(tmp_path)
    target = repo / "bad_f401.py"
    result = _run_codex(
        {"tool_input": {"file_path": str(target)}},
        cwd=repo,
        env={"WRITING_PYTHON_PYTHON": str(_failing_parser(tmp_path))},
    )
    assert result.returncode == 0
    assert result.stdout == result.stderr == ""


BEGIN = "# writing-python gate begin"
END = "# writing-python gate end"


def _rendered_legacy_block() -> str:
    template = (PLUGIN_DIR / "hooks" / "codex" / "managed_block.toml").read_text(
        encoding="utf-8"
    )
    return template.replace("__PLUGIN_ROOT__", str(PLUGIN_DIR))


def _append_block(text: str, block: str) -> str:
    separator = (
        ""
        if not text or text.endswith("\n\n")
        else ("\n" if text.endswith("\n") else "\n\n")
    )
    return f"{text}{separator}{block}"


def _run_installer(config: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "bash",
            str(_INSTALL),
            "--plugin-root",
            str(PLUGIN_DIR),
            "--config",
            str(config),
            *arguments,
        ],
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )


@pytest.mark.parametrize("mode", [(), ("--uninstall",)])
def test_migration_absent_file_does_not_create_config(
    tmp_path: Path, mode: tuple[str, ...]
) -> None:
    config = tmp_path / "missing-parent" / "config.toml"
    result = _run_installer(config, *mode, "--agents-dir", str(tmp_path / "agents"))
    assert result.returncode == 0
    assert not config.exists()
    assert not config.parent.exists()


def test_rollback_absent_file_creates_exact_legacy_block(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    result = _run_installer(config, "--rollback")
    assert result.returncode == 0
    assert config.read_text(encoding="utf-8") == _rendered_legacy_block()


def test_installer_escapes_unusual_plugin_root(tmp_path: Path) -> None:
    unusual_root = tmp_path / 'plugin "quoted"\nline-🧪'
    unusual_root.mkdir()
    config = tmp_path / "config.toml"
    result = subprocess.run(
        [
            "bash",
            str(_INSTALL),
            "--plugin-root",
            str(unusual_root),
            "--config",
            str(config),
            "--rollback",
        ],
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )
    assert result.returncode == 0
    tomllib.loads(config.read_text(encoding="utf-8"))


# The five plain metacharacter fragments plus one complete command
# substitution payload -- the same list the Grok installer tests use.
_SHELL_METACHARACTER_FRAGMENTS = [
    'has "double" quotes and a space',
    "has 'single' quotes",
    "has a $DOLLAR token",
    "has a $(touch INJECTED) substitution",
    "has a `touch INJECTED` backtick",
    "has a \\ backslash",
]


@pytest.mark.parametrize("fragment", _SHELL_METACHARACTER_FRAGMENTS)
def test_installer_command_is_shell_safe_for_metacharacter_roots(
    tmp_path: Path, fragment: str
) -> None:
    """The legacy config block's command must survive any plugin root a
    filesystem permits: shlex-splitting it must yield exactly
    ["bash", <script path>], for both the PostToolUse and Stop entries.
    """
    plugin_root = tmp_path / fragment
    plugin_root.mkdir()
    config = tmp_path / "config.toml"

    result = subprocess.run(
        [
            "bash",
            str(_INSTALL),
            "--plugin-root",
            str(plugin_root),
            "--config",
            str(config),
            "--rollback",
        ],
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )

    assert result.returncode == 0, result.stderr
    data = tomllib.loads(config.read_text(encoding="utf-8"))
    for hook_name, script in (
        ("PostToolUse", "codex_post_edit.sh"),
        ("Stop", "codex_coarse_typecheck.sh"),
    ):
        command = data["hooks"][hook_name][0]["hooks"][0]["command"]
        assert shlex.split(command) == [
            "bash",
            f"{plugin_root}/hooks/common/{script}",
        ]


@pytest.mark.parametrize("fragment", _SHELL_METACHARACTER_FRAGMENTS)
def test_installer_command_does_not_execute_shell_metacharacters_in_plugin_root(
    tmp_path: Path, fragment: str
) -> None:
    """A plugin root is attacker-influenced. The legacy config block's
    command must never be able to run a shell command via the installed
    PostToolUse or Stop entries. shlex.split (the sibling test above) is
    only a Python approximation of shell word splitting; running the
    installed command through bash -c is what actually proves safety.
    """
    marker = tmp_path / "INJECTED"
    plugin_root = tmp_path / fragment
    plugin_root.mkdir()
    config = tmp_path / "config.toml"

    result = subprocess.run(
        [
            "bash",
            str(_INSTALL),
            "--plugin-root",
            str(plugin_root),
            "--config",
            str(config),
            "--rollback",
        ],
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )
    assert result.returncode == 0, result.stderr

    data = tomllib.loads(config.read_text(encoding="utf-8"))
    for hook_name in ("PostToolUse", "Stop"):
        command = data["hooks"][hook_name][0]["hooks"][0]["command"]
        subprocess.run(
            ["bash", "-c", command], capture_output=True, text=True, cwd=tmp_path
        )
        assert not marker.exists(), f"{hook_name} command executed injected shell code"


def _state_text(state: str) -> str | None:
    block = _rendered_legacy_block()
    states = {
        "absent-file": None,
        "absent-block": 'model = "x"\n',
        "valid-block": f'model = "x"\n{block}theme = "dark"\n',
        "duplicate-begin": f"{BEGIN}\n{BEGIN}\n{END}\n",
        "duplicate-end": f"{BEGIN}\n{END}\n{END}\n",
        "begin-only": f"{BEGIN}\n",
        "end-only": f"{END}\n",
        "reversed": f"{END}\n{BEGIN}\n",
        "marker-like": f'note = "{BEGIN} and {END}"\n# prefix {BEGIN}\n',
    }
    return states[state]


@pytest.mark.parametrize("mode", ["normal", "uninstall", "rollback"])
@pytest.mark.parametrize(
    "state",
    [
        "absent-file",
        "absent-block",
        "valid-block",
        "duplicate-begin",
        "duplicate-end",
        "begin-only",
        "end-only",
        "reversed",
        "marker-like",
    ],
)
def test_migration_state_matrix(tmp_path: Path, mode: str, state: str) -> None:
    config = tmp_path / "config.toml"
    before_text = _state_text(state)
    if before_text is not None:
        config.write_text(before_text, encoding="utf-8")
        config.chmod(0o640)
    arguments = {
        "normal": (),
        "uninstall": ("--uninstall",),
        "rollback": ("--rollback",),
    }[mode]

    result = _run_installer(config, *arguments)

    invalid = state in {
        "duplicate-begin",
        "duplicate-end",
        "begin-only",
        "end-only",
        "reversed",
    }
    if invalid:
        assert result.returncode != 0
        assert config.read_text(encoding="utf-8") == before_text
        assert stat.S_IMODE(config.stat().st_mode) == 0o640
        assert list(config.parent.glob(f".{config.name}.*.tmp")) == []
        return
    assert result.returncode == 0
    if mode != "rollback":
        if state == "absent-file":
            assert not config.exists()
        elif state == "valid-block":
            assert config.read_text(encoding="utf-8") == (
                'model = "x"\ntheme = "dark"\n'
            )
        else:
            assert config.read_text(encoding="utf-8") == before_text
    elif state == "absent-file":
        assert config.read_text(encoding="utf-8") == _rendered_legacy_block()
    elif state in {"absent-block", "marker-like"}:
        assert config.read_text(encoding="utf-8") == _append_block(
            before_text or "", _rendered_legacy_block()
        )
    else:
        assert config.read_text(encoding="utf-8") == (
            'model = "x"\n' + _rendered_legacy_block() + 'theme = "dark"\n'
        )
    if before_text is not None:
        assert stat.S_IMODE(config.stat().st_mode) == 0o640


@pytest.mark.parametrize("mode", [(), ("--uninstall",), ("--rollback",)])
def test_migration_preserves_crlf_outside_exact_markers(
    tmp_path: Path, mode: tuple[str, ...]
) -> None:
    config = tmp_path / "config.toml"
    block = _rendered_legacy_block().replace("\n", "\r\n")
    before = f'model = "x"\r\n{block}theme = "dark"\r\n'.encode()
    config.write_bytes(before)
    config.chmod(0o640)

    result = _run_installer(config, *mode)

    assert result.returncode == 0
    if mode == ("--rollback",):
        expected = (
            b'model = "x"\r\n'
            + _rendered_legacy_block().encode()
            + b'theme = "dark"\r\n'
        )
    else:
        expected = b'model = "x"\r\ntheme = "dark"\r\n'
    assert config.read_bytes() == expected
    assert stat.S_IMODE(config.stat().st_mode) == 0o640


@pytest.mark.parametrize(
    ("before", "separator"),
    [
        ("", ""),
        ('model = "x"', "\n\n"),
        ('model = "x"\n', "\n"),
        ('model = "x"\n\n', ""),
    ],
)
def test_rollback_appends_only_required_newlines(
    tmp_path: Path, before: str, separator: str
) -> None:
    config = tmp_path / "config.toml"
    config.write_text(before, encoding="utf-8")

    result = _run_installer(config, "--rollback")

    assert result.returncode == 0
    assert config.read_text(encoding="utf-8") == (
        before + separator + _rendered_legacy_block()
    )


@pytest.mark.parametrize(
    ("before", "separator"),
    [
        (b'model = "x"\r\n', b"\n"),
        (b'model = "x"\r\n\r\n', b""),
        (b'model = "x"\n\r\n', b""),
    ],
)
def test_rollback_counts_crlf_as_one_logical_line_ending(
    tmp_path: Path, before: bytes, separator: bytes
) -> None:
    config = tmp_path / "config.toml"
    config.write_bytes(before)

    result = _run_installer(config, "--rollback")

    assert result.returncode == 0
    assert config.read_bytes() == (
        before + separator + _rendered_legacy_block().encode("utf-8")
    )


@pytest.mark.parametrize("mode", [(), ("--uninstall",), ("--rollback",)])
@pytest.mark.parametrize("dangling", [False, True])
def test_migration_rejects_symlink_config_without_mutation(
    tmp_path: Path, mode: tuple[str, ...], dangling: bool
) -> None:
    target = tmp_path / "target.toml"
    target_bytes = b'model = "target"\n'
    if not dangling:
        target.write_bytes(target_bytes)
        target.chmod(0o640)
    config = tmp_path / "config.toml"
    config.symlink_to(target)
    link_target = config.readlink()

    result = _run_installer(config, *mode)

    assert result.returncode != 0
    assert config.is_symlink()
    assert config.readlink() == link_target
    if dangling:
        assert not target.exists()
    else:
        assert target.read_bytes() == target_bytes
        assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert list(config.parent.glob(f".{config.name}.*.tmp")) == []


@pytest.mark.parametrize(
    "arguments",
    [
        ("--config", "--rollback"),
        ("--config",),
        ("--plugin-root", "--rollback"),
        ("--plugin-root",),
        ("--rollback", "--uninstall"),
        ("--uninstall", "--rollback"),
        ("--rollback", "--rollback", "--uninstall"),
        ("--uninstall", "--uninstall", "--rollback"),
        ("--unknown",),
    ],
)
def test_migration_rejects_invalid_arguments_without_writing(
    tmp_path: Path, arguments: tuple[str, ...]
) -> None:
    config = tmp_path / "config.toml"
    before = b'model = "unchanged"\n'
    config.write_bytes(before)
    config.chmod(0o640)

    result = _run_installer(config, *arguments)

    assert result.returncode != 0
    assert config.read_bytes() == before
    assert stat.S_IMODE(config.stat().st_mode) == 0o640
    assert list(config.parent.glob(f".{config.name}.*.tmp")) == []


@pytest.mark.parametrize(
    "arguments",
    [
        ("--config", "--rollback"),
        ("--config",),
        ("--plugin-root", "--rollback"),
        ("--plugin-root",),
        ("--rollback", "--uninstall"),
        ("--uninstall", "--rollback"),
        ("--rollback", "--rollback", "--uninstall"),
        ("--uninstall", "--uninstall", "--rollback"),
        ("--unknown",),
    ],
)
def test_migration_argument_errors_do_not_create_parent(
    tmp_path: Path, arguments: tuple[str, ...]
) -> None:
    config = tmp_path / "missing-parent" / "config.toml"

    result = _run_installer(config, *arguments)

    assert result.returncode != 0
    assert not config.parent.exists()


@pytest.mark.parametrize("mode", [(), ("--uninstall",), ("--rollback",)])
@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\x85"])
def test_migration_does_not_treat_unicode_separator_as_line_ending(
    tmp_path: Path, mode: tuple[str, ...], separator: str
) -> None:
    config = tmp_path / "config.toml"
    before = (
        f"# marker-like{separator}{BEGIN}\n# marker-like{separator}{END}\n"
    ).encode()
    config.write_bytes(before)

    result = _run_installer(config, *mode)

    assert result.returncode == 0
    expected = (
        before
        if mode != ("--rollback",)
        else before + b"\n" + _rendered_legacy_block().encode("utf-8")
    )
    assert config.read_bytes() == expected


def _multiline_marker_text(kind: str, newline: str) -> str:
    delimiters = {
        "basic": ('note = """', '"""'),
        "basic-escaped": ('note = """', '"""'),
        "literal": ("note = '''", "'''"),
    }
    opening, closing = delimiters[kind]
    lines = [opening, "inside"]
    if kind == "basic-escaped":
        lines.append('escaped delimiter: \\"""')
    lines.extend([BEGIN, END, closing])
    return newline.join(lines) + newline


@pytest.mark.parametrize("mode", ["normal", "uninstall", "rollback"])
@pytest.mark.parametrize("real_block", [False, True])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("kind", ["basic", "basic-escaped", "literal"])
def test_migration_ignores_exact_markers_inside_multiline_strings(
    tmp_path: Path,
    mode: str,
    real_block: bool,
    newline: str,
    kind: str,
) -> None:
    config = tmp_path / "config.toml"
    string_text = _multiline_marker_text(kind, newline)
    block = _rendered_legacy_block().replace("\n", newline)
    before = (string_text + (block if real_block else "")).encode()
    config.write_bytes(before)
    config.chmod(0o640)
    arguments = {
        "normal": (),
        "uninstall": ("--uninstall",),
        "rollback": ("--rollback",),
    }[mode]

    result = _run_installer(config, *arguments)

    assert result.returncode == 0, result.stderr
    if mode != "rollback":
        expected = string_text.encode()
    elif real_block:
        expected = string_text.encode() + _rendered_legacy_block().encode()
    else:
        expected = string_text.encode() + b"\n" + _rendered_legacy_block().encode()
    assert config.read_bytes() == expected
    assert stat.S_IMODE(config.stat().st_mode) == 0o640


@pytest.mark.parametrize("mode", [(), ("--uninstall",), ("--rollback",)])
def test_migration_rejects_unclosed_multiline_string_without_writing(
    tmp_path: Path, mode: tuple[str, ...]
) -> None:
    config = tmp_path / "config.toml"
    before = f'note = """\n{BEGIN}\n{END}\n'.encode()
    config.write_bytes(before)
    config.chmod(0o640)

    result = _run_installer(config, *mode)

    assert result.returncode != 0
    assert config.read_bytes() == before
    assert stat.S_IMODE(config.stat().st_mode) == 0o640
    assert list(config.parent.glob(f".{config.name}.*.tmp")) == []


def test_codex_installer_help_prints_the_usage_block_without_the_generated_header() -> (
    None
):
    """--help must show the usage block, and neither the header nor code.

    The rendered file carries three do-not-edit header lines the template
    does not, so the `sed` help window is expressed in rendered line
    numbers. A header change that does not shift it silently truncates
    --help, which is exactly what happened when the header was introduced.
    """
    result = subprocess.run(
        ["bash", str(_INSTALL), "--help"], capture_output=True, text=True
    )

    assert result.returncode == 0, result.stderr
    assert "GENERATED FILE" not in result.stdout
    assert "Regenerate with: just hooks" not in result.stdout
    assert "set -euo pipefail" not in result.stdout
    assert result.stdout.startswith(
        "# install_codex_hooks.sh — install the Codex agents and remove the legacy hook block"
    )
    assert result.stdout.rstrip("\n").endswith("# trusted in the Codex TUI (/hooks).")


_AGENT_NAMES = ("python-implementer.toml", "python-reviewer.toml")


def _agent_plugin_root(tmp_path: Path, *, hashes: str | None = None) -> Path:
    """A plugin root holding the shipped agent TOMLs, as the Codex build stages it."""
    root = tmp_path / "plugin"
    (root / "agents").mkdir(parents=True)
    for name in _AGENT_NAMES:
        shutil.copy(PLUGIN_DIR / "agents" / name, root / "agents" / name)
    shutil.copy(
        PLUGIN_DIR / "agents" / "python-implementer.md",
        root / "agents" / "python-implementer.md",
    )
    if hashes is not None:
        (root / "agents" / "agent-hashes.txt").write_text(hashes, encoding="utf-8")
    return root


def _run_agent_installer(
    plugin_root: Path, codex_home: Path, *arguments: str
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["CODEX_HOME"] = str(codex_home)
    return subprocess.run(
        ["bash", str(_INSTALL), "--plugin-root", str(plugin_root), *arguments],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def test_installer_copies_agent_tomls_into_codex_home_agents(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"

    result = _run_agent_installer(root, codex_home)

    assert result.returncode == 0, result.stderr
    agents = codex_home / "agents"
    assert sorted(path.name for path in agents.iterdir()) == list(_AGENT_NAMES)
    for name in _AGENT_NAMES:
        assert (agents / name).read_bytes() == (root / "agents" / name).read_bytes()
        assert stat.S_IMODE((agents / name).stat().st_mode) == 0o644
    assert not (codex_home / "config.toml").exists()


def test_installer_agents_dir_defaults_beside_the_config(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    config = tmp_path / "elsewhere" / "config.toml"

    result = _run_agent_installer(
        root, tmp_path / "unused-home", "--config", str(config)
    )

    assert result.returncode == 0, result.stderr
    assert sorted(p.name for p in (config.parent / "agents").iterdir()) == list(
        _AGENT_NAMES
    )
    assert not (tmp_path / "unused-home").exists()


def test_installer_agent_install_is_idempotent(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"
    _run_agent_installer(root, codex_home)
    target = codex_home / "agents" / "python-reviewer.toml"
    target.chmod(0o600)

    result = _run_agent_installer(root, codex_home)

    assert result.returncode == 0, result.stderr
    assert "already current" in result.stdout
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert list((codex_home / "agents").glob(".*.tmp")) == []


def test_installer_refreshes_an_older_shipped_agent(tmp_path: Path) -> None:
    old = b'name = "python-reviewer"\n# an older shipped version\n'
    old_digest = hashlib.sha256(old).hexdigest()
    root = _agent_plugin_root(tmp_path, hashes=f"{old_digest}  python-reviewer.toml\n")
    codex_home = tmp_path / "codex-home"
    target = codex_home / "agents" / "python-reviewer.toml"
    target.parent.mkdir(parents=True)
    target.write_bytes(old)
    target.chmod(0o640)

    result = _run_agent_installer(root, codex_home)

    assert result.returncode == 0, result.stderr
    assert f"updated Codex agent {target}" in result.stdout
    assert target.read_bytes() == (root / "agents" / target.name).read_bytes()
    assert stat.S_IMODE(target.stat().st_mode) == 0o640


def test_installer_keeps_an_edited_agent_and_fails(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"
    target = codex_home / "agents" / "python-implementer.toml"
    target.parent.mkdir(parents=True)
    edited = b'name = "python-implementer"\n# my own edit\n'
    target.write_bytes(edited)

    result = _run_agent_installer(root, codex_home)

    assert result.returncode == 1
    assert target.read_bytes() == edited
    assert f"kept {target}" in result.stderr
    assert "Move it aside" in result.stderr
    # The other agent is still installed.
    assert (codex_home / "agents" / "python-reviewer.toml").is_file()


def test_installer_never_writes_through_an_agent_symlink(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"
    elsewhere = tmp_path / "elsewhere.toml"
    elsewhere.write_bytes(b"# not ours\n")
    target = codex_home / "agents" / "python-reviewer.toml"
    target.parent.mkdir(parents=True)
    target.symlink_to(elsewhere)

    for arguments in ((), ("--uninstall",)):
        result = _run_agent_installer(root, codex_home, *arguments)
        assert f"kept {target}" in result.stderr
        assert target.is_symlink()
        assert elsewhere.read_bytes() == b"# not ours\n"


def test_uninstall_removes_shipped_agents_and_keeps_edited_ones(
    tmp_path: Path,
) -> None:
    old = b"# an older shipped reviewer\n"
    root = _agent_plugin_root(
        tmp_path,
        hashes=f"{hashlib.sha256(old).hexdigest()}  python-reviewer.toml\n",
    )
    codex_home = tmp_path / "codex-home"
    agents = codex_home / "agents"
    agents.mkdir(parents=True)
    (agents / "python-reviewer.toml").write_bytes(old)
    (agents / "python-implementer.toml").write_bytes(b"# my own edit\n")
    (agents / "someone-else.toml").write_bytes(b"# unrelated\n")

    result = _run_agent_installer(root, codex_home, "--uninstall")

    assert result.returncode == 0, result.stderr
    assert sorted(p.name for p in agents.iterdir()) == [
        "python-implementer.toml",
        "someone-else.toml",
    ]
    assert "Delete it yourself" in result.stderr


def test_uninstall_without_installed_agents_creates_nothing(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"

    result = _run_agent_installer(root, codex_home, "--uninstall")

    assert result.returncode == 0, result.stderr
    assert not codex_home.exists()


def test_rollback_leaves_agents_alone(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"

    result = _run_agent_installer(root, codex_home, "--rollback")

    assert result.returncode == 0, result.stderr
    assert (codex_home / "config.toml").is_file()
    assert not (codex_home / "agents").exists()


def test_config_error_stops_before_any_agent_is_written(tmp_path: Path) -> None:
    """An invalid legacy config stops the run before any agent is written."""
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"
    codex_home.mkdir()
    (codex_home / "config.toml").write_text(f"{BEGIN}\n", encoding="utf-8")

    result = _run_agent_installer(root, codex_home)

    assert result.returncode != 0
    assert not (codex_home / "agents").exists()
