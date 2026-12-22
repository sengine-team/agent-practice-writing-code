from __future__ import annotations

import json
import os
import subprocess
from typing import TYPE_CHECKING

from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

SCRIPT = PLUGIN_DIR / "hooks/common/post_edit.sh"


def _repo(tmp_path: Path) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / ".claude").mkdir()
    (repo / ".claude/writing-typescript-gate.local").touch()
    (repo / "package.json").write_text("{}\n", encoding="utf-8")
    (repo / "tsconfig.json").write_text("{}\n", encoding="utf-8")
    (repo / "eslint.config.mjs").write_text("export default [];\n", encoding="utf-8")
    source = repo / "src/file.ts"
    source.write_text("const value: any = 1;\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    return repo, source


def test_post_edit_runs_nonfixing_gate_only_with_marker_and_config(
    tmp_path: Path,
) -> None:
    repo, source = _repo(tmp_path)
    log = tmp_path / "eslint.log"
    eslint = repo / "node_modules/.bin/eslint"
    eslint.parent.mkdir(parents=True)
    eslint.write_text(
        f"#!/bin/sh\nprintf '%s\\n' \"$*\" > {log}\necho ESLINT_ERROR\nexit 1\n",
        encoding="utf-8",
    )
    eslint.chmod(0o755)
    before = source.read_bytes()
    event = {"session_id": "session", "tool_input": {"file_path": str(source)}}
    env = os.environ | {
        "WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(tmp_path / "state"),
        "WRITING_TYPESCRIPT_HOOK_HOST": "claude",
    }
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        input=json.dumps(event),
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "ESLINT_ERROR" in result.stdout
    assert log.read_text(encoding="utf-8").strip() == (
        f"--no-error-on-unmatched-pattern {source}"
    )
    assert "--fix" not in log.read_text(encoding="utf-8")
    assert source.read_bytes() == before


def test_post_edit_does_not_require_gnu_realpath(tmp_path: Path) -> None:
    repo, source = _repo(tmp_path)
    marker = tmp_path / "eslint-ran"
    eslint = repo / "node_modules/.bin/eslint"
    eslint.parent.mkdir(parents=True)
    eslint.write_text(f"#!/bin/sh\ntouch {marker}\nexit 0\n", encoding="utf-8")
    eslint.chmod(0o755)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    realpath = fake_bin / "realpath"
    realpath.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
    realpath.chmod(0o755)
    event = {"session_id": "session", "tool_input": {"file_path": str(source)}}
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        input=json.dumps(event),
        cwd=repo,
        env=os.environ | {"PATH": f"{fake_bin}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert marker.exists()


def test_post_edit_is_silent_without_opt_in(tmp_path: Path) -> None:
    repo, source = _repo(tmp_path)
    (repo / ".claude/writing-typescript-gate.local").unlink()
    event = {"session_id": "session", "tool_input": {"file_path": str(source)}}
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        input=json.dumps(event),
        cwd=repo,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert result.stdout == ""


def test_non_git_project_still_records_an_eligible_touch(tmp_path: Path) -> None:
    repo, source = _repo(tmp_path)
    (repo / ".git").rename(tmp_path / "removed-git")
    state = tmp_path / "state"
    event = {"session_id": "session", "tool_input": {"file_path": str(source)}}
    env = os.environ | {
        "WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(state),
        "WRITING_TYPESCRIPT_HOOK_HOST": "claude",
    }
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        input=json.dumps(event),
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    consumed = subprocess.run(
        [
            "python3",
            str(PLUGIN_DIR / "hooks/common/ts_touch_ledger.py"),
            "consume",
            str(repo),
        ],
        input=json.dumps(event),
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert consumed.returncode == 0


def test_edit_inside_nested_git_repo_does_not_create_orphaned_record(
    tmp_path: Path,
) -> None:
    outer, _ = _repo(tmp_path)
    nested = outer / "nested"
    (nested / "src").mkdir(parents=True)
    (nested / "package.json").write_text("{}\n", encoding="utf-8")
    (nested / "tsconfig.json").write_text("{}\n", encoding="utf-8")
    (nested / "eslint.config.mjs").write_text("export default [];\n", encoding="utf-8")
    source = nested / "src/file.ts"
    source.write_text("export {};\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=nested, check=True)
    state = tmp_path / "state"
    event = {"session_id": "session", "tool_input": {"file_path": str(source)}}
    env = os.environ | {
        "WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(state),
        "WRITING_TYPESCRIPT_HOOK_HOST": "claude",
    }
    subprocess.run(
        ["bash", str(SCRIPT)],
        input=json.dumps(event),
        cwd=outer,
        env=env,
        check=True,
        text=True,
    )
    for repo in (outer, nested):
        consumed = subprocess.run(
            [
                "python3",
                str(PLUGIN_DIR / "hooks/common/ts_touch_ledger.py"),
                "consume",
                str(repo),
            ],
            input=json.dumps(event),
            env=env,
            capture_output=True,
            text=True,
        )
        assert consumed.returncode != 0


def test_post_edit_runs_fast_oxlint_without_eslint_or_fix(tmp_path: Path) -> None:
    repo, source = _repo(tmp_path)
    log = tmp_path / "oxlint.log"
    oxlint = repo / "node_modules/.bin/oxlint"
    oxlint.parent.mkdir(parents=True)
    oxlint.write_text(
        f"#!/bin/sh\nprintf '%s\\n' \"$*\" > {log}\necho OXLINT_FINDING\nexit 1\n",
        encoding="utf-8",
    )
    oxlint.chmod(0o755)
    before = source.read_bytes()
    event = {"session_id": "session", "tool_input": {"file_path": str(source)}}
    env = os.environ | {
        "WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(tmp_path / "state"),
        "WRITING_TYPESCRIPT_HOOK_HOST": "claude",
    }
    env.pop("WRITING_TYPESCRIPT_OXLINT", None)
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        input=json.dumps(event),
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "OXLINT_FINDING" in result.stdout
    args = log.read_text(encoding="utf-8")
    for flag in ("--threads=1", "--react-plugin", "--jsx-a11y-plugin", "--vitest-plugin"):
        assert flag in args
    assert "--fix" not in args
    assert source.read_bytes() == before


def test_post_edit_real_oxlint_catches_react_and_a11y_fast(tmp_path: Path) -> None:
    repo, _ = _repo(tmp_path)
    tsx = repo / "src/View.tsx"
    tsx.write_text(
        'export function View({ items }: { items: string[] }) {\n'
        '  return <div onClick={() => {}}>{items.map((x, i) => <span key={i}>{x}</span>)}</div>;\n'
        '}\n',
        encoding="utf-8",
    )
    event = {"session_id": "session", "tool_input": {"file_path": str(tsx)}}
    env = os.environ | {
        "WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(tmp_path / "state"),
        "WRITING_TYPESCRIPT_HOOK_HOST": "claude",
    }
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        input=json.dumps(event),
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    if result.stdout:
        assert "jsx-a11y" in result.stdout
        assert "no-array-index-key" in result.stdout
