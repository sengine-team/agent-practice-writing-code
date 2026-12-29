"""POSIX static checks never execute candidate programs or project recipes."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import PLUGIN_DIR
from posix_static import SHELLCHECK_OPTIONAL

GATE = PLUGIN_DIR / "skills/writing-posix-shell/resolve_gate.sh"
TOOLS = Path(__file__).resolve().parents[4] / ".superpowers/shell-tools/bin"
GOOD = '#!/bin/sh\nset -eu\nprintf "%s\\n" ok\n'


def invoke(
    root: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/bash", str(GATE), args[0], str(root), *args[1:]]
        if args
        else ["/bin/bash", str(GATE), str(root)],
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )


def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    (root / ".nobackup").touch()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    return root


def real_env() -> dict[str, str]:
    return {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}


def fake_env(
    tmp_path: Path, *, missing: str = "", fail: str = ""
) -> tuple[dict[str, str], Path]:
    binary = tmp_path / "bin"
    binary.mkdir()
    (binary / ".nobackup").touch()
    for name in ("python3", "git"):
        target = shutil.which(name)
        assert target
        (binary / name).symlink_to(target)
    log = tmp_path / "commands.jsonl"
    stub = f"""#!{sys.executable}
import json, os, pathlib, sys
with open(os.environ["COMMAND_LOG"], "a") as output:
    output.write(json.dumps([pathlib.Path(sys.argv[0]).name, sys.argv[1:]]) + "\\n")
if "--to-json" in sys.argv:
    print('{{"Stmts": []}}')
sys.exit(1 if pathlib.Path(sys.argv[0]).name == os.environ.get("FAIL_TOOL") else 0)
"""
    for name in ("dash", "busybox", "bash", "shfmt", "shellcheck", "shellspec", "make"):
        if name != missing:
            (binary / name).write_text(stub)
            (binary / name).chmod(0o755)
    return {
        **os.environ,
        "PATH": str(binary),
        "COMMAND_LOG": str(log),
        "FAIL_TOOL": fail,
    }, log


def records(log: Path) -> list[list[object]]:
    return (
        [json.loads(line) for line in log.read_text().splitlines()]
        if log.exists()
        else []
    )


def test_print_mode_executes_nothing(tmp_path: Path) -> None:
    root = project(tmp_path)
    env, log = fake_env(tmp_path)
    result = invoke(root, env=env)
    assert result.returncode == 0, result.stderr
    assert all(
        f"{role}:" in result.stdout
        for role in ("source", "syntax", "format", "lint", "test")
    )
    assert not records(log)


def test_static_preserves_argv_and_does_not_run_recipes(tmp_path: Path) -> None:
    root = project(tmp_path)
    name = "-space ' tab\t newline\n.sh"
    (root / name).write_text(GOOD + "touch NEVER\n")
    (root / "shell-conventions.toml").write_text(
        '[posix.gate]\nsyntax="touch NEVER"\ntest="touch NEVER"\n[posix.tests]\ndash="touch NEVER"\nbusybox-ash="touch NEVER"\n'
    )
    env, log = fake_env(tmp_path)
    result = invoke(root, "--run", name, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    absolute = str(root / name)
    calls = records(log)
    assert ["dash", ["-n", absolute]] in calls
    assert ["busybox", ["ash", "-n", absolute]] in calls
    assert [
        "shellcheck",
        ["--shell=sh", "--enable=" + ",".join(SHELLCHECK_OPTIONAL), "--", absolute],
    ] in calls
    assert ["shfmt", ["-ln", "posix", "--to-json", "--filename", absolute]] in calls
    assert not (root / "NEVER").exists()
    assert not any(call[0] == "shellspec" for call in calls)


@pytest.mark.parametrize("missing", ["dash", "busybox", "shfmt", "shellcheck"])
def test_missing_tools_are_incomplete(tmp_path: Path, missing: str) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD)
    env, _ = fake_env(tmp_path, missing=missing)
    assert invoke(root, "--run", "ok.sh", env=env).returncode == 2


@pytest.mark.parametrize("fail", ["dash", "busybox", "shfmt", "shellcheck"])
def test_findings_fail(tmp_path: Path, fail: str) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD)
    env, _ = fake_env(tmp_path, fail=fail)
    assert invoke(root, "--run", "ok.sh", env=env).returncode == 1


@pytest.mark.parametrize("name", [None, "bash.bash", "unknown.sh", "escape.sh"])
def test_no_applicable_unknown_or_escape(tmp_path: Path, name: str | None) -> None:
    root = project(tmp_path)
    (root / "bash.bash").write_text("#!/bin/bash\nset -euo pipefail\n")
    (root / "unknown.sh").write_text("printf unknown\n")
    outside = tmp_path / "outside.sh"
    outside.write_text(GOOD)
    (root / "escape.sh").symlink_to(outside)
    env, _ = fake_env(tmp_path)
    assert (
        invoke(root, "--run", *([] if name is None else [name]), env=env).returncode
        == 2
    )


def test_real_syntax_does_not_execute_bodies(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD + "touch NEVER\n")
    result = invoke(root, "--run", "ok.sh", env=real_env())
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (root / "NEVER").exists()
    (root / "ok.sh").write_text("#!/bin/sh\nset -eu\nif\n")
    assert invoke(root, "--run", "ok.sh", env=real_env()).returncode == 1


@pytest.mark.parametrize("configured", [False, True])
def test_real_editorconfig_respected(tmp_path: Path, configured: bool) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(
        '#!/bin/sh\nset -eu\nif true; then\n  printf "%s\\n" ok\nfi\n'
    )
    (root / ".editorconfig").write_text(
        "root = true\n[*]\nindent_style = space\nindent_size = 2\n"
    )
    if configured:
        (root / "shell-conventions.toml").write_text('[files]\n"ok.sh"="posix"\n')
    result = invoke(root, "--run", "ok.sh", env=real_env())
    assert result.returncode == 0, result.stdout + result.stderr


def test_real_editorconfig_format_ignore(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(
        '#!/bin/sh\nset -eu\nif true; then\n   printf "%s\\n" ok\nfi\n'
    )
    (root / ".editorconfig").write_text("root = true\n[ok.sh]\nignore = true\n")
    (root / "shell-conventions.toml").write_text('[files]\n"ok.sh"="posix"\n')
    result = invoke(root, "--run", "ok.sh", env=real_env())
    assert result.returncode == 0, result.stdout + result.stderr


def test_real_shellcheck_project_config_respected(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text('#!/bin/sh\nset -eu\nprintf "%s\\n" $UNQUOTED\n')
    (root / ".shellcheckrc").write_text("disable=SC2086\n")
    assert invoke(root, "--run", "ok.sh", env=real_env()).returncode == 1
    (root / ".shellcheckrc").write_text("disable=SC2086,SC2154\n")
    result = invoke(root, "--run", "ok.sh", env=real_env())
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "body",
    [
        "set -o pipefail\nprintf ok\n",
        "printf '%s\\n' $'a\\nb'\n",
        "local value=1\nprintf '%s\\n' \"$value\"\n",
        "values=(one two)\n",
    ],
)
def test_real_2017_rejects_newer_or_bash_extensions(tmp_path: Path, body: str) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text("#!/bin/sh\nset -eu\n" + body)
    assert invoke(root, "--run", "ok.sh", env=real_env()).returncode == 1


def test_classify_has_single_json_object(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "program").write_text(GOOD)
    result = invoke(root, "--classify", "program")
    assert result.returncode == 0
    assert json.loads(result.stdout) == {
        "path": "program",
        "dialect": "posix",
        "reason": "recognized POSIX shebang",
    }


def test_missing_python_incomplete(tmp_path: Path) -> None:
    root = project(tmp_path)
    assert invoke(root, env={**os.environ, "PATH": str(root)}).returncode == 2
