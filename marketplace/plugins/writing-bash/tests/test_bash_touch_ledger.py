"""Predicate and marker identity regression coverage."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from bash_hook_support import event, fake_gate, invoke, setup_repo
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("text", "accepted"),
    [
        ("#!/bin/bash\n", True),
        ("#!/bin/sh\n", False),
        ("#!/bin/dash\n", False),
        ("echo unknown\n", False),
    ],
)
def test_predicate_classifies_bash_and_posix(
    tmp_path: Path, text: str, accepted: bool
) -> None:
    repo, _ = setup_repo(tmp_path)
    path = repo / "script"
    path.write_text(text)
    spec = importlib.util.spec_from_file_location(
        "bash_hook_predicate", PLUGIN_DIR / "hooks/common/file_predicate.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.accepts_file(repo, path) is accepted


def test_touch_is_one_shot_and_host_session_isolated(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / "script"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    log = fake_gate(tmp_path, env)
    invoke(repo, env, "post_edit.sh", event(path))
    for host, session in [("codex", "session"), ("claude", "other")]:
        assert (
            invoke(
                repo,
                {**env, "WRITING_BASH_HOOK_HOST": host},
                "coarse_check.sh",
                {"session_id": session},
            ).stdout
            == ""
        )
    assert (
        "static finding"
        in invoke(repo, env, "coarse_check.sh", {"session_id": "session"}).stdout
    )
    size = log.stat().st_size
    assert invoke(repo, env, "coarse_check.sh", {"session_id": "session"}).stdout == ""
    assert log.stat().st_size == size


def test_dialect_change_invalidates_touch(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / "script"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    fake_gate(tmp_path, env)
    invoke(repo, env, "post_edit.sh", event(path))
    path.write_text("#!/bin/sh\n")
    invoke(repo, env, "post_edit.sh", event(path))
    assert invoke(repo, env, "coarse_check.sh", {"session_id": "session"}).stdout == ""


def test_delete_does_not_read_missing_file(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / "script"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    fake_gate(tmp_path, env)
    invoke(repo, env, "post_edit.sh", event(path))
    path.unlink()
    invoke(repo, env, "post_edit.sh", event(path))
    result = subprocess.run(
        [
            sys.executable,
            str(PLUGIN_DIR / "hooks/common/bash_touch_ledger.py"),
            "consume",
            str(repo),
        ],
        env=env,
        input='{"session_id":"session"}',
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1


def test_repo_identity_is_isolated(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / "script"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    fake_gate(tmp_path, env)
    invoke(repo, env, "post_edit.sh", event(path))
    other = tmp_path / "other"
    other.mkdir()
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    marker = other / ".claude/writing-bash-gate.local"
    marker.parent.mkdir()
    marker.touch()
    assert invoke(other, env, "coarse_check.sh", {"session_id": "session"}).stdout == ""
    assert (
        "static finding"
        in invoke(repo, env, "coarse_check.sh", {"session_id": "session"}).stdout
    )


def test_forget_does_not_load_predicate_for_deleted_path(tmp_path: Path) -> None:
    import json
    import shutil

    repo, env = setup_repo(tmp_path)
    path = repo / "script"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    fake_gate(tmp_path, env)
    invoke(repo, env, "post_edit.sh", event(path))
    path.unlink()
    # Copy only the ledger and its modules: forget must work without the predicate payload.
    isolated = tmp_path / "payload/hooks/common/bash_touch_ledger.py"
    isolated.parent.mkdir(parents=True)
    shutil.copyfile(PLUGIN_DIR / "hooks/common/bash_touch_ledger.py", isolated)
    for module in (PLUGIN_DIR / "hooks/common").glob("ledger_*.py"):
        shutil.copyfile(module, isolated.with_name(module.name))
    result = subprocess.run(
        [sys.executable, str(isolated), "forget", str(repo)],
        env=env,
        input=json.dumps(event(path)),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert invoke(repo, env, "coarse_check.sh", {"session_id": "session"}).stdout == ""


def test_stop_revalidates_ownership_without_an_edit_event(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / "script"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    fake_gate(tmp_path, env)
    invoke(repo, env, "post_edit.sh", event(path))
    path.write_text("#!/bin/sh\n")
    assert invoke(repo, env, "coarse_check.sh", {"session_id": "session"}).stdout == ""
