"""Host event fixtures cover extensionless paths before predicate routing."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from posix_hook_support import event, fake_gate, invoke, setup_repo

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("host", ["claude", "codex", "grok"])
def test_extensionless_reaches_classifier_in_each_route(
    tmp_path: Path, host: str
) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / "script"
    path.write_text("#!/bin/sh\nset -eu\n")
    log = fake_gate(tmp_path, env)
    script = "post_edit.sh" if host == "claude" else f"{host}_post_edit.sh"
    payload = (
        event(path)
        if host != "grok"
        else {"sessionId": "session", "toolInput": {"filePath": str(path)}}
    )
    result = invoke(repo, env, script, payload)
    assert result.returncode == 0
    assert "static finding" in result.stdout
    assert log.exists()


def test_codex_batch_and_rename_delete_clear_matching_path(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    first, second = repo / "first", repo / "second"
    first.write_text("#!/bin/sh\nset -eu\n")
    second.write_text(first.read_text())
    log = fake_gate(tmp_path, env)
    payload = {
        "session_id": "session",
        "tool_input": {
            "patch": "*** Update File: first\n@@\n*** Update File: second\n@@\n"
        },
    }
    assert "static finding" in invoke(repo, env, "codex_post_edit.sh", payload).stdout
    assert log.read_bytes().count(b"--run\0") == 2
    second.unlink()
    invoke(
        repo,
        env,
        "codex_post_edit.sh",
        {"session_id": "session", "tool_input": {"patch": "*** Delete File: second\n"}},
    )
    size = log.stat().st_size
    assert (
        invoke(
            repo,
            {**env, "WRITING_POSIX_SHELL_HOOK_HOST": "codex"},
            "coarse_check.sh",
            {"session_id": "session"},
        ).stdout
        == ""
    )
    assert log.stat().st_size == size


@pytest.mark.parametrize("host", ["claude", "codex", "grok"])
@pytest.mark.parametrize("name", [" spaces ", "new\nline\n"])
def test_structured_paths_preserve_whitespace(
    tmp_path: Path, host: str, name: str
) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / name
    path.write_text("#!/bin/sh\nset -eu\n")
    log = fake_gate(tmp_path, env)
    script = "post_edit.sh" if host == "claude" else f"{host}_post_edit.sh"
    payload = (
        event(path)
        if host != "grok"
        else {"sessionId": "session", "toolInput": {"filePath": str(path)}}
    )
    invoke(repo, env, script, payload)
    assert bytes(path) + b"\0" in log.read_bytes()


@pytest.mark.parametrize("host", ["claude", "codex", "grok"])
def test_symlink_keeps_configured_lexical_path(tmp_path: Path, host: str) -> None:
    repo, env = setup_repo(tmp_path)
    target = repo / "data"
    target.write_text("echo hello\n")
    path = repo / "owned"
    path.symlink_to(target)
    (repo / "shell-conventions.toml").write_text('[files]\nowned="posix"\n')
    log = fake_gate(tmp_path, env)
    script = "post_edit.sh" if host == "claude" else f"{host}_post_edit.sh"
    payload = (
        event(path)
        if host != "grok"
        else {"sessionId": "session", "toolInput": {"filePath": str(path)}}
    )
    invoke(repo, env, script, payload)
    assert bytes(path) + b"\0" in log.read_bytes()


def test_codex_move_records_new_ownership(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    old, new = repo / "old", repo / "new"
    old.write_text("#!/bin/sh\nset -eu\n")
    log = fake_gate(tmp_path, env)
    invoke(repo, env, "codex_post_edit.sh", event(old))
    old.rename(new)
    payload = {
        "session_id": "session",
        "tool_input": {"patch": "*** Update File: old\n*** Move to: new\n"},
    }
    invoke(repo, env, "codex_post_edit.sh", payload)
    assert bytes(new) + b"\0" in log.read_bytes()
    assert (
        "static finding"
        in invoke(repo, env, "codex_coarse_check.sh", {"session_id": "session"}).stdout
    )


@pytest.mark.parametrize("host", ["claude", "codex", "grok"])
def test_relative_whitespace_only_filename_reaches_classifier(
    tmp_path: Path, host: str
) -> None:
    from pathlib import Path

    repo, env = setup_repo(tmp_path)
    name = " \t "
    path = repo / name
    path.write_text("#!/bin/sh\nset -eu\n")
    log = fake_gate(tmp_path, env)
    script = "post_edit.sh" if host == "claude" else f"{host}_post_edit.sh"
    payload = (
        event(Path(name))
        if host != "grok"
        else {"sessionId": "session", "toolInput": {"filePath": name}}
    )
    result = invoke(repo, env, script, payload)
    assert result.returncode == 0
    assert "static finding" in result.stdout
    assert bytes(path) + b"\0" in log.read_bytes()


@pytest.mark.parametrize("host", ["claude", "codex", "grok"])
@pytest.mark.parametrize("change", ["delete", "dialect"])
def test_changed_path_forgets_only_its_matching_touch(
    tmp_path: Path, host: str, change: str
) -> None:
    repo, env = setup_repo(tmp_path)
    first, second = repo / "first", repo / "second"
    first.write_text("#!/bin/sh\nset -eu\n")
    second.write_text(first.read_text())
    log = fake_gate(tmp_path, env)
    script = "post_edit.sh" if host == "claude" else f"{host}_post_edit.sh"
    stop = "coarse_check.sh" if host == "claude" else f"{host}_coarse_check.sh"

    def payload(path: Path) -> object:
        if host == "grok":
            return {"sessionId": "session", "toolInput": {"filePath": str(path)}}
        return event(path)

    invoke(repo, env, script, payload(first))
    invoke(repo, env, script, payload(second))
    if change == "delete":
        first.unlink()
    else:
        first.write_text("#!/bin/bash\nset -euo pipefail\n")
    assert invoke(repo, env, script, payload(first)).stdout == ""
    stop_event = {"sessionId" if host == "grok" else "session_id": "session"}
    assert "static finding" in invoke(repo, env, stop, stop_event).stdout
    assert log.read_bytes().endswith(bytes(second) + b"\0")
    # A matching change clears the pending touch before Stop can reuse it.
    invoke(repo, env, script, payload(second))
    if change == "delete":
        second.unlink()
    else:
        second.write_text("#!/bin/bash\nset -euo pipefail\n")
    invoke(repo, env, script, payload(second))
    assert invoke(repo, env, stop, stop_event).stdout == ""


@pytest.mark.parametrize("action", ["update", "delete", "move", "move-ignored"])
@pytest.mark.parametrize("name", [" script ", " \t ", '"script"'])
def test_codex_patch_headers_preserve_filename_whitespace(
    tmp_path: Path, action: str, name: str
) -> None:
    repo, env = setup_repo(tmp_path)
    old, new = repo / name, repo / " moved "
    source = "#!/bin/sh\nset -eu\n"
    old.write_text(source)
    log = fake_gate(tmp_path, env)
    if action != "update":
        invoke(repo, env, "codex_post_edit.sh", event(old))
    before = log.read_bytes() if log.exists() else b""
    if action == "delete":
        old.unlink()
        patch = f"*** Delete File: {name}\n"
    elif action.startswith("move"):
        old.rename(new)
        if action == "move-ignored":
            (repo / "shell-conventions.toml").write_text(
                '[files]\n" moved "="ignore"\n'
            )
        patch = f"*** Update File: {name}\n*** Move to: {new.name}\n"
    else:
        patch = f"*** Update File: {name}\n@@\n"
    result = invoke(
        repo,
        env,
        "codex_post_edit.sh",
        {"session_id": "session", "tool_input": {"patch": patch}},
    )
    assert result.returncode == 0
    if action in {"update", "move"}:
        expected = new if action == "move" else old
        assert (
            log.read_bytes()
            == before + b"--run\0" + bytes(repo) + b"\0" + bytes(expected) + b"\0"
        )
        assert (
            "static finding"
            in invoke(
                repo, env, "codex_coarse_check.sh", {"session_id": "session"}
            ).stdout
        )
        assert log.read_bytes().endswith(bytes(expected) + b"\0")
    else:
        # Re-create the old owned file so stale ownership revalidation cannot mask
        # a failure to forget its exact whitespace-bearing lexical identity.
        old.write_text(source)
        assert (
            invoke(repo, env, "codex_coarse_check.sh", {"session_id": "session"}).stdout
            == ""
        )
        assert log.read_bytes() == before
    assert (
        invoke(repo, env, "codex_coarse_check.sh", {"session_id": "session"}).stdout
        == ""
    )


@pytest.mark.parametrize("host", ["claude", "codex", "grok"])
@pytest.mark.parametrize("distractor", [False, True])
def test_real_nested_relative_event_uses_hook_cwd_and_records_same_path(
    tmp_path: Path, host: str, distractor: bool
) -> None:
    repo, env = setup_repo(tmp_path)
    nested = repo / "nested"
    nested.mkdir()
    path = nested / "script"
    source = "#!/bin/sh\nset -eu\n" + "touch ran-body\necho unquoted $variable\n"
    path.write_text(source)
    if distractor:
        (repo / "script").write_text(
            "#!/bin/sh\nset -eu\n" + "printf '%s\\n' root-distractor\n"
        )
    script = "post_edit.sh" if host == "claude" else f"{host}_post_edit.sh"
    stop_script = "coarse_check.sh" if host == "claude" else f"{host}_coarse_check.sh"
    post_event = (
        {"sessionId": "session", "toolInput": {"filePath": "script"}}
        if host == "grok"
        else {"session_id": "session", "tool_input": {"file_path": "script"}}
    )
    stop_event = {"sessionId" if host == "grok" else "session_id": "session"}
    post = invoke(nested, env, script, post_event)
    stop = invoke(repo, env, stop_script, stop_event)
    for result in (post, stop):
        assert result.returncode == 0
        assert "lint: 'nested/script': status 1" in result.stdout
        assert "lint: 'script':" not in result.stdout
    assert invoke(repo, env, stop_script, stop_event).stdout == ""
    assert not (repo / "ran-body").exists()
    assert not (nested / "ran-body").exists()
    assert path.read_text() == source
