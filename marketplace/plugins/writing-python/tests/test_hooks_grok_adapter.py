"""Tests for Grok PostToolUse adapter and global hooks install."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR, TESTS_DIR

if TYPE_CHECKING:
    from pathlib import Path

_GROK = PLUGIN_DIR / "hooks" / "common" / "grok_post_edit.sh"
_GROK_STOP = PLUGIN_DIR / "hooks" / "common" / "grok_coarse_typecheck.sh"
_INSTALL = PLUGIN_DIR / "hooks" / "grok" / "install_grok_hooks.sh"
_FIXTURE = TESTS_DIR / "fixtures" / "hook_projects" / "with_ruff"
_REPO_ROOT = PLUGIN_DIR.parents[2]

# The five plain metacharacter fragments plus one complete command
# substitution payload. Every fragment is checked structurally (shlex.split)
# and, since shlex is only a Python approximation of shell word splitting,
# by actually running the installed command through bash -c.
_SHELL_METACHARACTER_FRAGMENTS = [
    'has "double" quotes and a space',
    "has 'single' quotes",
    "has a $DOLLAR token",
    "has a $(touch INJECTED) substitution",
    "has a `touch INJECTED` backtick",
    "has a \\ backslash",
]


def test_shipped_grok_adapter_has_no_canary_residue() -> None:
    adapter = _GROK.read_text(encoding="utf-8")

    assert "/tmp/sdt-docs-canary" not in adapter
    assert not (_REPO_ROOT / "_canary_commit_trigger.py").exists()


def _run_grok(
    stdin_obj: dict,  # type: ignore[type-arg]
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    process_env = os.environ.copy()
    process_env["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_DIR)
    if env:
        process_env.update(env)
    return subprocess.run(
        ["bash", str(_GROK)],
        input=json.dumps(stdin_obj),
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


def test_grok_camelcase_write_path_style_autofix(tmp_path: Path) -> None:
    repo = _make_opt_in_repo(tmp_path)
    messy = repo / "messy.py"
    messy.write_text("import sys\nimport os\nx=1\n", encoding="utf-8")
    r = _run_grok(
        {
            "hookEventName": "post_tool_use",
            "toolName": "write",
            "toolInput": {
                "path": str(messy),
                "contents": "import sys\nimport os\nx=1\n",
            },
        },
        cwd=repo,
    )
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    text = messy.read_text(encoding="utf-8")
    assert "x = 1" in text
    assert text.index("import os") < text.index("import sys")
    # stdout may be advisory JSON even if Grok ignores it for model inject
    assert "additionalContext" in r.stdout or "Applied style autofix" in r.stdout


@pytest.mark.parametrize("filename", [" module.py", "module.py ", "module.py\n"])
def test_grok_preserves_whitespace_in_relative_python_filename(
    tmp_path: Path, filename: str
) -> None:
    repo = _make_opt_in_repo(tmp_path)
    target = repo / filename
    target.write_text("import sys\nimport os\nx=1\n", encoding="utf-8")

    result = _run_grok(
        {
            "hookEventName": "post_tool_use",
            "toolName": "write",
            "toolInput": {"path": target.name},
        },
        cwd=repo,
    )

    assert result.returncode == 0
    text = target.read_text(encoding="utf-8")
    assert "x = 1" in text
    assert text.index("import os") < text.index("import sys")


def test_grok_search_replace_file_path_f401(tmp_path: Path) -> None:
    repo = _make_opt_in_repo(tmp_path)
    bad = repo / "bad_f401.py"
    r = _run_grok(
        {
            "toolName": "search_replace",
            "toolInput": {"filePath": str(bad), "old_string": "a", "new_string": "b"},
        },
        cwd=repo,
    )
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert "import json" in bad.read_text(encoding="utf-8")
    assert "F401" in r.stdout or "json" in r.stdout


def test_grok_non_py_silent(tmp_path: Path) -> None:
    repo = _make_opt_in_repo(tmp_path)
    md = repo / "notes.md"
    md.write_text("hi\n", encoding="utf-8")
    r = _run_grok({"toolName": "write", "toolInput": {"path": str(md)}}, cwd=repo)
    assert r.returncode == 0
    assert r.stdout.strip() == ""


def test_shared_post_payload_preserves_session_id(tmp_path: Path) -> None:
    target = tmp_path / "module.py"
    target.write_text("x = 1\n", encoding="utf-8")
    captured = tmp_path / "captured.json"
    child = tmp_path / "capture.sh"
    child.write_text(f"#!/usr/bin/env bash\ncat > '{captured}'\n", encoding="utf-8")
    child.chmod(0o755)

    result = _run_grok(
        {"sessionId": "grok-session", "toolInput": {"path": str(target)}},
        cwd=tmp_path,
        env={"WRITING_PYTHON_POST_BODY": str(child)},
    )

    assert result.returncode == 0
    assert (
        json.loads(captured.read_text(encoding="utf-8"))["sessionId"] == "grok-session"
    )


@pytest.mark.parametrize("failure", ["temp", "capture", "child"])
@pytest.mark.parametrize("script", [_GROK, _GROK_STOP])
def test_grok_wrappers_fail_open_on_infrastructure_errors(
    tmp_path: Path, script: Path, failure: str
) -> None:
    env = {**os.environ, "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR)}
    temp_log = tmp_path / "temp.log"
    child_log: Path | None = None
    if failure == "temp":
        failed_temp = tmp_path / "failed-temp.sh"
        failed_temp.write_text(
            f"#!/usr/bin/env bash\nprintf called > '{temp_log}'\nexit 9\n",
            encoding="utf-8",
        )
        failed_temp.chmod(0o755)
        env["WRITING_PYTHON_MKTEMP"] = str(failed_temp)
    elif failure == "capture":
        capture_dir = tmp_path / "capture-dir"
        capture_dir.mkdir()
        fake_temp = tmp_path / "directory-temp.sh"
        fake_temp.write_text(
            f"#!/usr/bin/env bash\nprintf called > '{temp_log}'\n"
            f"printf '%s\\n' '{capture_dir}'\n",
            encoding="utf-8",
        )
        fake_temp.chmod(0o755)
        env["WRITING_PYTHON_MKTEMP"] = str(fake_temp)
    else:
        child = tmp_path / "failing-child.sh"
        child_log = tmp_path / "child.log"
        child.write_text(
            f"#!/usr/bin/env bash\nprintf called > '{child_log}'\n"
            "printf 'partial output'\nexit 7\n",
            encoding="utf-8",
        )
        child.chmod(0o755)
        variable = (
            "WRITING_PYTHON_POST_BODY"
            if script == _GROK
            else "WRITING_PYTHON_COARSE_BODY"
        )
        env[variable] = str(child)
    payload = (
        {"sessionId": "session", "toolInput": {"path": str(tmp_path / "mod.py")}}
        if script == _GROK
        else {"sessionId": "session"}
    )
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")

    result = subprocess.run(
        ["bash", str(script)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=env,
    )

    assert result.returncode == 0
    assert result.stdout == result.stderr == ""
    if failure in {"temp", "capture"}:
        assert temp_log.read_text(encoding="utf-8") == "called"
    else:
        assert child_log is not None
        assert child_log.read_text(encoding="utf-8") == "called"


def test_install_grok_hooks_idempotent(tmp_path: Path) -> None:
    hooks_dir = tmp_path / "hooks"
    # peon sibling must survive
    hooks_dir.mkdir()
    (hooks_dir / "peon-bridge.json").write_text('{"hooks":{}}\n', encoding="utf-8")
    cmd = [
        "bash",
        str(_INSTALL),
        "--plugin-root",
        str(PLUGIN_DIR),
        "--hooks-dir",
        str(hooks_dir),
    ]
    r1 = subprocess.run(cmd, capture_output=True, text=True)
    assert r1.returncode == 0, r1.stderr
    target = hooks_dir / "writing-python-gate.json"
    assert target.is_file()
    body = target.read_text(encoding="utf-8")
    assert "grok_post_edit.sh" in body
    assert str(PLUGIN_DIR) in body
    assert "write|search_replace" in body
    assert (hooks_dir / "peon-bridge.json").is_file()

    r2 = subprocess.run(cmd, capture_output=True, text=True)
    assert r2.returncode == 0, r2.stderr
    assert list(hooks_dir.glob("writing-python-gate.json")) == [target]

    r3 = subprocess.run([*cmd, "--uninstall"], capture_output=True, text=True)
    assert r3.returncode == 0, r3.stderr
    assert not target.exists()
    assert (hooks_dir / "peon-bridge.json").is_file()


def test_grok_installer_writes_valid_json_for_a_quoted_plugin_root(
    tmp_path: Path,
) -> None:
    """A plugin root containing a quote must still produce parseable JSON.

    The old raw string replace escaped backslashes only, so a quote in the
    path wrote a file Grok silently skipped.
    """
    plugin_root = tmp_path / 'root "quoted"'
    plugin_root.mkdir()
    hooks_dir = tmp_path / "grokhome" / "hooks"
    hooks_dir.mkdir(parents=True)
    target = hooks_dir / "writing-python-gate.json"

    result = subprocess.run(
        [
            "bash",
            str(_INSTALL),
            "--plugin-root",
            str(plugin_root),
            "--hooks-dir",
            str(hooks_dir),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    raw = target.read_text(encoding="utf-8")
    written = json.loads(raw)
    assert "__PLUGIN_ROOT__" not in raw
    command = written["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
    assert str(plugin_root) in command


@pytest.mark.parametrize("fragment", _SHELL_METACHARACTER_FRAGMENTS)
def test_grok_installer_command_is_shell_safe_for_metacharacter_roots(
    tmp_path: Path, fragment: str
) -> None:
    """The installed command must survive any plugin root a filesystem
    permits: shlex-splitting it must yield exactly ["bash", <script path>],
    for both the PostToolUse and Stop entries.
    """
    plugin_root = tmp_path / fragment
    plugin_root.mkdir()
    hooks_dir = tmp_path / "grokhome" / "hooks"
    hooks_dir.mkdir(parents=True)
    target = hooks_dir / "writing-python-gate.json"

    result = subprocess.run(
        [
            "bash",
            str(_INSTALL),
            "--plugin-root",
            str(plugin_root),
            "--hooks-dir",
            str(hooks_dir),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    written = json.loads(target.read_text(encoding="utf-8"))
    for section, script in (
        ("PostToolUse", "grok_post_edit.sh"),
        ("Stop", "grok_coarse_typecheck.sh"),
    ):
        command = written["hooks"][section][0]["hooks"][0]["command"]
        assert shlex.split(command) == [
            "bash",
            f"{plugin_root}/hooks/common/{script}",
        ]


@pytest.mark.parametrize("fragment", _SHELL_METACHARACTER_FRAGMENTS)
def test_grok_installer_command_does_not_execute_shell_metacharacters_in_plugin_root(
    tmp_path: Path, fragment: str
) -> None:
    """A plugin root is attacker-influenced (e.g. a user's home directory
    name). It must never be able to run a shell command via the installed
    gate's PostToolUse or Stop entries. shlex.split (the sibling test above)
    is only a Python approximation of shell word splitting; running the
    installed command through bash -c is what actually proves safety.
    """
    marker = tmp_path / "INJECTED"
    plugin_root = tmp_path / fragment
    plugin_root.mkdir()
    hooks_dir = tmp_path / "grokhome" / "hooks"
    hooks_dir.mkdir(parents=True)
    target = hooks_dir / "writing-python-gate.json"

    result = subprocess.run(
        [
            "bash",
            str(_INSTALL),
            "--plugin-root",
            str(plugin_root),
            "--hooks-dir",
            str(hooks_dir),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr

    written = json.loads(target.read_text(encoding="utf-8"))
    for section in ("PostToolUse", "Stop"):
        command = written["hooks"][section][0]["hooks"][0]["command"]
        subprocess.run(
            ["bash", "-c", command], capture_output=True, text=True, cwd=tmp_path
        )
        assert not marker.exists(), f"{section} command executed injected shell code"


def test_grok_installer_leaves_non_command_fields_unquoted(tmp_path: Path) -> None:
    """Only a string reached under a "command" key is shell-quoted.

    A future gate template that adds __PLUGIN_ROOT__ to some other field
    (a "cwd", a "description") must keep getting the raw path, not a
    shlex-quoted one -- quoting a field nothing shell-parses would corrupt
    it instead of protecting it. This pins that half of the contract; the
    tests above pin the "command" half.
    """
    fixture_root = tmp_path / "fixture-plugin"
    grok_dir = fixture_root / "hooks" / "grok"
    grok_dir.mkdir(parents=True)
    shutil.copy(_INSTALL, grok_dir / "install_grok_hooks.sh")
    (grok_dir / "writing-python-gate.json").write_text(
        json.dumps(
            {
                "command": "bash __PLUGIN_ROOT__/hooks/common/grok_post_edit.sh",
                "nested": ["__PLUGIN_ROOT__", {"root": "__PLUGIN_ROOT__"}],
            }
        ),
        encoding="utf-8",
    )
    plugin_root = tmp_path / 'plugin "quoted" root'
    plugin_root.mkdir()
    hooks_dir = tmp_path / "grokhome" / "hooks"
    hooks_dir.mkdir(parents=True)
    target = hooks_dir / "writing-python-gate.json"

    result = subprocess.run(
        [
            "bash",
            str(grok_dir / "install_grok_hooks.sh"),
            "--plugin-root",
            str(plugin_root),
            "--hooks-dir",
            str(hooks_dir),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    written = json.loads(target.read_text(encoding="utf-8"))
    assert written["command"] == (
        f"bash {shlex.quote(str(plugin_root))}/hooks/common/grok_post_edit.sh"
    )
    assert written["nested"] == [str(plugin_root), {"root": str(plugin_root)}]


def test_grok_installer_help_prints_the_usage_block_without_the_generated_header() -> (
    None
):
    """--help must show the usage block, and neither the header nor code.

    The rendered file carries three do-not-edit header lines the template
    does not, so the `sed` help window is expressed in rendered line
    numbers. A header change that does not shift it silently truncates
    --help.
    """
    result = subprocess.run(
        ["bash", str(_INSTALL), "--help"], capture_output=True, text=True
    )

    assert result.returncode == 0, result.stderr
    assert "GENERATED FILE" not in result.stdout
    assert "Regenerate with: make hooks" not in result.stdout
    assert "set -euo pipefail" not in result.stdout
    assert result.stdout.startswith(
        "# install_grok_hooks.sh — install writing-python into ~/.grok/hooks/"
    )
    assert result.stdout.rstrip("\n").endswith(
        "# settings or plugin_hooks. After install, start a new Grok session or /hooks reload."
    )
