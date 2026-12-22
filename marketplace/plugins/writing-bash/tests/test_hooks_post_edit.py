"""Classify every path before running the read-only static backstop."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from bash_hook_support import event, fake_gate, invoke, setup_repo

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("name", ["script", "script.sh", "script.bash", "odd\nname\n"])
def test_owned_paths_get_static_checks(tmp_path: Path, name: str) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / name
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    log = fake_gate(tmp_path, env)
    result = invoke(repo, env, "post_edit.sh", event(path))
    assert result.returncode == 0
    assert "advisory" in result.stdout
    assert log.read_bytes().split(b"\0")[:-1] == [b"--run", bytes(repo), bytes(path)]
    assert path.read_text() == "#!/bin/bash\nset -euo pipefail\n"


@pytest.mark.parametrize(
    "text",
    ["#!/bin/sh\necho x\n", "#!/bin/zsh\necho x\n", "#!/usr/bin/python3\nprint(1)\n"],
)
def test_sibling_paths_are_silent(tmp_path: Path, text: str) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / "script.sh"
    path.write_text(text)
    log = fake_gate(tmp_path, env)
    assert invoke(repo, env, "post_edit.sh", event(path)).stdout == ""
    assert not log.exists()
    assert invoke(repo, env, "coarse_check.sh", {"session_id": "session"}).stdout == ""


def test_unknown_sh_advises_without_touch(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / "script.sh"
    path.write_text("echo ambiguous\n")
    log = fake_gate(tmp_path, env)
    assert "routing" in invoke(repo, env, "post_edit.sh", event(path)).stdout
    assert invoke(repo, env, "coarse_check.sh", {"session_id": "session"}).stdout == ""
    assert not log.exists()


@pytest.mark.parametrize(
    "payload", [None, [], {}, {"tool_input": []}, {"tool_input": {"file_path": 12}}]
)
def test_malformed_events_fail_open(tmp_path: Path, payload: object) -> None:
    repo, env = setup_repo(tmp_path)
    result = invoke(repo, env, "post_edit.sh", payload)
    assert result.returncode == 0
    assert result.stdout == ""


def test_unrelated_file_is_silent_and_keeps_prior_owned_touch(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / "script"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    fake_gate(tmp_path, env)
    invoke(repo, env, "post_edit.sh", event(path))
    unrelated = repo / "README.md"
    unrelated.write_text("ordinary prose\n")
    assert invoke(repo, env, "post_edit.sh", event(unrelated)).stdout == ""
    assert (
        "static finding"
        in invoke(repo, env, "coarse_check.sh", {"session_id": "session"}).stdout
    )


def test_outside_symlink_is_silent(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    outside = tmp_path / "outside"
    outside.write_text("#!/bin/bash\nset -euo pipefail\n")
    path = repo / "alias"
    path.symlink_to(outside)
    log = fake_gate(tmp_path, env)
    assert invoke(repo, env, "post_edit.sh", event(path)).stdout == ""
    assert not log.exists()


def test_nested_config_scope_matches_static_invocation(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    nested = repo / "package"
    nested.mkdir()
    path = nested / "script"
    path.write_text("echo configured\n")
    (nested / "shell-conventions.toml").write_text('[files]\n"package/script"="bash"\n')
    log = fake_gate(tmp_path, env)
    assert "static finding" in invoke(repo, env, "post_edit.sh", event(path)).stdout
    assert log.read_bytes().split(b"\0")[:-1] == [b"--run", bytes(nested), bytes(path)]
