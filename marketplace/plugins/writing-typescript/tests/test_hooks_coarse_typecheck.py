from __future__ import annotations

import json
import os
import subprocess
from typing import TYPE_CHECKING

from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

SCRIPT = PLUGIN_DIR / "hooks/common/coarse_typecheck.sh"
LEDGER = PLUGIN_DIR / "hooks/common/ts_touch_ledger.py"


def test_stop_runs_only_printed_typecheck_once_after_eligible_touch(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude/writing-typescript-gate.local").touch()
    (repo / "Makefile").write_text(
        "typecheck:\n\t@echo TYPE_ERROR\n\t@exit 1\n", encoding="utf-8"
    )
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        "#!/bin/sh\nprintf 'root: %s\\nmanager: make\\nlint: make lint\\ntypecheck: make typecheck\\ntest: make test\\n' \"$1\"\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    state = tmp_path / "state"
    event = {"session_id": "session"}
    env = os.environ | {
        "WRITING_TYPESCRIPT_GATE_RESOLVER": str(resolver),
        "WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(state),
        "WRITING_TYPESCRIPT_HOOK_HOST": "claude",
    }
    recorded = subprocess.run(
        ["python3", str(LEDGER), "record", str(repo)],
        input=json.dumps(event),
        env=env,
        capture_output=True,
        text=True,
    )
    assert recorded.returncode == 0
    first = subprocess.run(
        ["bash", str(SCRIPT)],
        input=json.dumps(event),
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    second = subprocess.run(
        ["bash", str(SCRIPT)],
        input=json.dumps(event),
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    assert first.returncode == 0
    assert "TYPE_ERROR" in first.stdout
    assert "make typecheck" in first.stdout
    assert second.stdout == ""


def test_stop_without_touch_is_silent(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    event = {"session_id": "session"}
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        input=json.dumps(event),
        cwd=repo,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert result.stdout == ""


def test_stop_resolves_from_touched_file_in_nested_package(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    package = repo / "packages/child"
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude/writing-typescript-gate.local").touch()
    (repo / "package.json").write_text("{}\n", encoding="utf-8")
    (repo / "Makefile").write_text(
        "typecheck:\n\t@echo ROOT_ERROR\n\t@exit 1\n", encoding="utf-8"
    )
    (package / "src").mkdir(parents=True)
    (package / "node_modules/.bin").mkdir(parents=True)
    (package / "package.json").write_text("{}\n", encoding="utf-8")
    (package / "tsconfig.json").write_text("{}\n", encoding="utf-8")
    (package / "eslint.config.mjs").write_text("export default [];\n", encoding="utf-8")
    (package / "Makefile").write_text(
        "typecheck:\n\t@echo CHILD_ERROR\n\t@exit 1\n", encoding="utf-8"
    )
    eslint = package / "node_modules/.bin/eslint"
    eslint.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    eslint.chmod(0o755)
    source = package / "src/file.ts"
    source.write_text("export {};\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        "#!/bin/sh\n"
        f"printf '%s' \"$1\" > {resolver_log}\n"
        f'case "$1" in {package}/*) root={package} ;; *) root={repo} ;; esac\n'
        "printf 'root: %s\\nmanager: make\\nlint: make -C . lint\\ntypecheck: make -C . typecheck\\ntest: make -C . test\\n' \"$root\"\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    event = {"session_id": "session", "tool_input": {"file_path": str(source)}}
    env = os.environ | {
        "WRITING_TYPESCRIPT_GATE_RESOLVER": str(resolver),
        "WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(tmp_path / "state"),
        "WRITING_TYPESCRIPT_HOOK_HOST": "claude",
    }
    post = subprocess.run(
        ["bash", str(PLUGIN_DIR / "hooks/common/post_edit.sh")],
        input=json.dumps(event),
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    stopped = subprocess.run(
        ["bash", str(SCRIPT)],
        input=json.dumps(event),
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    assert post.returncode == 0
    assert stopped.returncode == 0
    assert "CHILD_ERROR" in stopped.stdout
    assert "ROOT_ERROR" not in stopped.stdout
    assert resolver_log.read_text(encoding="utf-8") == str(source)
