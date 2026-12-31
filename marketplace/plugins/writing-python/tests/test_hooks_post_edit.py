"""Tests for the advisory PostToolUse post_edit.sh hook body."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from conftest import PLUGIN_DIR, TESTS_DIR

if TYPE_CHECKING:
    from collections.abc import Mapping

_POST = PLUGIN_DIR / "hooks" / "common" / "post_edit.sh"
_LEDGER = PLUGIN_DIR / "hooks" / "common" / "python_touch_ledger.py"
_FIXTURE = TESTS_DIR / "fixtures" / "hook_projects" / "with_ruff"


def _post_edit(
    stdin_obj: Mapping[str, object],
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    e = os.environ.copy()
    e["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_DIR)
    if env:
        e.update(env)
    if cwd is None:
        match stdin_obj:
            case {"tool_input": {"file_path": str(file_path)}}:
                cwd = Path(file_path).parent
            case _:
                pass
    return subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps(stdin_obj),
        capture_output=True,
        text=True,
        env=e,
        cwd=cwd,
    )


def _make_repo(tmp_path: Path, *, opt_in: bool = False) -> Path:
    """Copy with_ruff fixture into a fresh git repo under tmp_path."""
    repo = tmp_path / "repo"
    shutil.copytree(_FIXTURE, repo)
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "init"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    if opt_in:
        marker = repo / ".claude" / "writing-python-gate.local"
        marker.parent.mkdir(parents=True)
        marker.write_text("")
        # intentionally untracked — do not git-add
    return repo


def test_no_opt_in_silent(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, opt_in=False)
    bad = repo / "bad_f401.py"
    r = _post_edit({"tool_input": {"file_path": str(bad)}})
    assert r.returncode == 0
    assert "additionalContext" not in r.stdout
    assert r.stdout.strip() == "" or "hookSpecificOutput" not in r.stdout


def test_python_edit_records_touch_before_opt_in(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, opt_in=False)
    state = tmp_path / "touch-state"
    event = {
        "session_id": "claude-session",
        "tool_input": {"file_path": str(repo / "good.py")},
    }
    env = {
        "WRITING_PYTHON_HOOK_HOST": "claude",
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(state),
    }

    result = _post_edit(event, env=env, cwd=repo)
    consumed = subprocess.run(
        ["python3", str(_LEDGER), "consume", str(repo)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env={**os.environ, **env},
    )

    assert result.returncode == 0
    assert consumed.returncode == 0


def test_opt_in_bad_file_advisory(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, opt_in=True)
    bad = repo / "bad_f401.py"
    r = _post_edit({"tool_input": {"file_path": str(bad)}})
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert "additionalContext" in r.stdout
    assert "F401" in r.stdout or "json" in r.stdout
    payload = json.loads(r.stdout)
    ctx = payload["hookSpecificOutput"]["additionalContext"]
    assert payload["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
    assert "writing-python gate" in ctx


def test_opt_in_good_file_silent(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, opt_in=True)
    good = repo / "good.py"
    r = _post_edit({"tool_input": {"file_path": str(good)}})
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert "additionalContext" not in r.stdout
    assert r.stdout.strip() == "" or "hookSpecificOutput" not in r.stdout


def test_non_py_path_silent(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, opt_in=True)
    md = repo / "notes.md"
    md.write_text("hello\n")
    r = _post_edit({"tool_input": {"file_path": str(md)}})
    assert r.returncode == 0
    assert r.stdout.strip() == ""


def test_advisory_includes_ruff_pin(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, opt_in=True)
    bad = repo / "bad_f401.py"
    pin = "0.14.0"
    r = _post_edit(
        {"tool_input": {"file_path": str(bad)}},
        env={"WRITING_PYTHON_RUFF_PIN": pin},
    )
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert f"ruff@{pin}" in r.stdout
    assert "additionalContext" in r.stdout


def test_opt_in_style_autofix_notifies_and_rewrites(tmp_path: Path) -> None:
    """Format + isort run when opt-in; agent is told; file on disk changes."""
    repo = _make_repo(tmp_path, opt_in=True)
    messy = repo / "messy_style.py"
    # Unsorted stdlib imports + unformatted assignment (format + isort both apply).
    messy.write_text("import sys\nimport os\nx=1\n", encoding="utf-8")
    before = messy.read_text(encoding="utf-8")
    r = _post_edit({"tool_input": {"file_path": str(messy)}})
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    after = messy.read_text(encoding="utf-8")
    assert after != before, "expected style autofix to mutate the file"
    assert "import os" in after
    assert "import sys" in after
    # isort: os before sys
    assert after.index("import os") < after.index("import sys")
    assert "x = 1" in after
    assert "additionalContext" in r.stdout
    assert "Applied style autofix" in r.stdout or "applied:" in r.stdout.lower()
    assert "re-read" in r.stdout.lower()
    assert (
        "format" in r.stdout.lower()
        or "isort" in r.stdout.lower()
        or "select I" in r.stdout
    )


def test_opt_in_preserves_newline_ended_python_path(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, opt_in=True)
    target = repo / "module.py\n"
    target.write_text("import sys\nimport os\nx=1\n", encoding="utf-8")

    result = _post_edit(
        {"tool_input": {"file_path": str(target)}},
        cwd=repo,
    )

    assert result.returncode == 0
    assert target.is_file()
    text = target.read_text(encoding="utf-8")
    assert "x = 1" in text
    assert text.index("import os") < text.index("import sys")


def test_no_opt_in_does_not_mutate_style(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, opt_in=False)
    messy = repo / "messy_style.py"
    messy.write_text("import sys\nimport os\nx=1\n", encoding="utf-8")
    before = messy.read_text(encoding="utf-8")
    r = _post_edit({"tool_input": {"file_path": str(messy)}})
    assert r.returncode == 0
    assert messy.read_text(encoding="utf-8") == before
    assert "additionalContext" not in r.stdout


def test_opt_in_does_not_autofix_f401(tmp_path: Path) -> None:
    """F401 stays advisory; unused import is not deleted by the style path."""
    repo = _make_repo(tmp_path, opt_in=True)
    bad = repo / "bad_f401.py"
    r = _post_edit({"tool_input": {"file_path": str(bad)}})
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    after = bad.read_text(encoding="utf-8")
    assert "import json" in after, "style autofix must not remove unused imports"
    # Content may gain formatting whitespace only; import line must remain.
    assert "json" in after
    assert "F401" in r.stdout or "json" in r.stdout
    assert "Remaining diagnostics" in r.stdout or "F401" in r.stdout


def test_post_edit_avoids_bash4_array_builtins() -> None:
    script = _POST.read_text(encoding="utf-8")

    assert "mapfile" not in script
    assert "readarray" not in script


def test_unresolvable_ruff_pin_stays_silent(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, opt_in=True)
    bad = repo / "bad_f401.py"
    r = _post_edit(
        {"tool_input": {"file_path": str(bad)}},
        env={"WRITING_PYTHON_RUFF_PIN": "99.99.99"},
    )
    assert r.returncode == 0
    assert r.stdout.strip() == ""
