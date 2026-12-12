"""The Bash backstop never runs project code or candidate bodies."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from collections.abc import Sequence

GATE = PLUGIN_DIR / "skills/writing-bash/resolve_gate.sh"
TOOLS = Path(__file__).resolve().parents[4] / ".superpowers/shell-tools/bin"
GOOD = '#!/usr/bin/env bash\nset -euo pipefail\nprintf "%s\\n" ok\n'


def invoke(
    root: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/bash", str(GATE), *args, str(root)]
        if not args or args[0] == "--full"
        else ["/bin/bash", str(GATE), args[0], str(root), *args[1:]],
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
    output.write(json.dumps([pathlib.Path(sys.argv[0]).name, sys.argv[1:], os.getcwd()]) + "\\n")
if "--to-json" in sys.argv:
    print('{{"Stmts": []}}')
if "--version" in sys.argv and pathlib.Path(sys.argv[0]).name == "bash":
    print('GNU bash, version 5.3.20(1)-release')
sys.exit(1 if pathlib.Path(sys.argv[0]).name == os.environ.get("FAIL_TOOL") else 0)
"""
    for name in ("bash", "shfmt", "shellcheck", "bats", "make"):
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


def test_print_mode_never_executes_tools(tmp_path: Path) -> None:
    root = project(tmp_path)
    env, log = fake_env(tmp_path)
    result = invoke(root, env=env)
    assert result.returncode == 0, result.stderr
    assert all(
        f"{role}:" in result.stdout
        for role in ("source", "syntax", "format", "lint", "test")
    )
    assert not records(log)


def test_run_uses_arrays_and_never_project_recipes(tmp_path: Path) -> None:
    root = project(tmp_path)
    name = "-unusual\nname.bash"
    (root / name).write_text(GOOD)
    (root / "shell-conventions.toml").write_text(
        '[bash.gate]\nsyntax="touch BAD"\ntest="touch BAD"\n'
    )
    env, log = fake_env(tmp_path)
    result = invoke(root, "--run", name, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    calls = records(log)
    absolute = str(root / name)
    assert ["bash", ["-n", "--", absolute], str(root)] in calls
    assert ["shfmt", ["-d", "--apply-ignore", "--", absolute], str(root)] in calls
    assert [
        "shellcheck",
        [
            "--shell=bash",
            "--enable=check-extra-masked-returns,deprecate-which",
            "--",
            absolute,
        ],
        str(root),
    ] in calls
    assert not (root / "BAD").exists()
    assert all(call[0] != "bats" for call in calls)


@pytest.mark.parametrize("missing", ["bash", "shfmt", "shellcheck"])
def test_missing_static_tool_is_incomplete(tmp_path: Path, missing: str) -> None:
    root = project(tmp_path)
    (root / "ok.bash").write_text(GOOD)
    env, _ = fake_env(tmp_path, missing=missing)
    assert invoke(root, "--run", "ok.bash", env=env).returncode == 2


@pytest.mark.parametrize("fail", ["bash", "shfmt", "shellcheck"])
def test_tool_findings_fail(tmp_path: Path, fail: str) -> None:
    root = project(tmp_path)
    (root / "ok.bash").write_text(GOOD)
    env, _ = fake_env(tmp_path, fail=fail)
    assert invoke(root, "--run", "ok.bash", env=env).returncode == 1


@pytest.mark.parametrize(
    "files", [(), ("sibling.sh",), ("unknown.sh",), ("escape.bash",)]
)
def test_empty_unknown_sibling_and_escape_are_incomplete(
    tmp_path: Path, files: Sequence[str]
) -> None:
    root = project(tmp_path)
    (root / "sibling.sh").write_text("#!/bin/sh\nexit 0\n")
    (root / "unknown.sh").write_text("echo ambiguous\n")
    outside = tmp_path / "outside.bash"
    outside.write_text(GOOD)
    (root / "escape.bash").symlink_to(outside)
    env, _ = fake_env(tmp_path)
    assert invoke(root, "--run", *files, env=env).returncode == 2


def test_full_runs_trusted_recipes_in_order(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.bash").write_text(GOOD)
    (root / "shell-conventions.toml").write_text(
        '[bash.gate]\nsyntax="printf s >> order"\nformat="printf f >> order"\nlint="printf l >> order"\ntest="printf t >> order"\n'
    )
    result = invoke(root, "--full")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (root / "order").read_text() == "sflt"


def test_absent_tests_are_incomplete(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.bash").write_text(GOOD)
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    assert invoke(root, "--full", env=env).returncode == 2


@pytest.mark.parametrize(
    ("fixture", "status"),
    [("valid.bats", 0), ("invalid.bats", 1), ("good.bash", 0), ("bad.bash", 1)],
)
def test_real_static_tools(tmp_path: Path, fixture: str, status: int) -> None:
    root = project(tmp_path)
    fixture_path = PLUGIN_DIR / "tests/fixtures/static" / fixture
    shutil.copyfile(fixture_path, root / fixture)
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", fixture, env=env)
    assert result.returncode == status, result.stdout + result.stderr
    assert not (root / "BODY_EXECUTED").exists()


def test_bats_never_receives_bash_n(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "valid.bats").write_text('@test "valid" {\n  touch BODY_EXECUTED\n}\n')
    env, log = fake_env(tmp_path)
    result = invoke(root, "--run", "valid.bats", env=env)
    assert result.returncode == 0, result.stdout
    calls = records(log)
    assert not any(call[0] == "bash" for call in calls)
    assert [
        "shellcheck",
        ["--shell=bats", "--", str(root / "valid.bats")],
        str(root),
    ] in calls
    assert not (root / "BODY_EXECUTED").exists()


@pytest.mark.parametrize(
    ("dialect", "name", "body"),
    [
        (
            "bash",
            "nested.bash",
            "#!/bin/bash\nset -euo pipefail\nif true; then\n  printf ok\nfi\n",
        ),
        ("bats", "nested.bats", '@test "ok" {\n  true\n}\n'),
        ("bats", "configured.sh", '@test "ok" {\n  true\n}\n'),
        ("bash", "library.sh", "helper() {\n  printf ok\n}\n"),
    ],
)
def test_real_editorconfig_printer_settings(
    tmp_path: Path, dialect: str, name: str, body: str
) -> None:
    root = project(tmp_path)
    (root / ".editorconfig").write_text(
        "root = true\n[*]\nindent_style = space\nindent_size = 2\n"
    )
    (root / name).write_text(body)
    libraries = f'\n[bash]\nlibraries=["{name}"]\n' if name == "library.sh" else ""
    (root / "shell-conventions.toml").write_text(
        f'[files]\n"{name}"="{dialect}"\n' + libraries
    )
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", name, env=env)
    assert result.returncode == 0, result.stdout + result.stderr


def test_real_editorconfig_ignore_is_not_a_format_failure(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / ".editorconfig").write_text("root = true\n[configured.sh]\nignore = true\n")
    (root / "configured.sh").write_text('@test "ok" {\n   true\n}\n')
    (root / "shell-conventions.toml").write_text('[files]\n"configured.sh"="bats"\n')
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", "configured.sh", env=env)
    assert result.returncode == 0, result.stdout + result.stderr


def test_bats_unsupported_shellcheck_is_incomplete(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "test.bats").write_text('@test "ok" { true; }\n')
    env, _ = fake_env(tmp_path, fail="shellcheck")
    assert invoke(root, "--run", "test.bats", env=env).returncode == 2


def test_missing_python_is_incomplete(tmp_path: Path) -> None:
    root = project(tmp_path)
    env = {**os.environ, "PATH": str(root)}
    assert invoke(root, env=env).returncode == 2


@pytest.mark.parametrize(
    "recipe", ["missing_recipe_command", "printf ok; missing_nested_command"]
)
def test_missing_full_recipe_command_is_incomplete(tmp_path: Path, recipe: str) -> None:
    root = project(tmp_path)
    (root / "ok.bash").write_text(GOOD)
    (root / "shell-conventions.toml").write_text(f'[bash.gate]\ntest="{recipe}"\n')
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    assert invoke(root, "--full", env=env).returncode == 2


def test_full_default_bats_executes_only_in_full(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "test.bats").write_text(
        '#!/usr/bin/env bats\n@test "behavior" {\n\ttouch BODY_EXECUTED\n}\n'
    )
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", "test.bats", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (root / "BODY_EXECUTED").exists()
    result = invoke(root, "--full", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (root / "BODY_EXECUTED").exists()


def test_bash_below_declared_floor_is_incomplete(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.bash").write_text(GOOD)
    (root / "shell-conventions.toml").write_text('[bash]\nminimum_version="99.0"\n')
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", "ok.bash", env=env)
    assert result.returncode == 2
    assert "99.0" in result.stdout


def test_actual_bash44_with_declared_lower_floor(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.bash").write_text(GOOD)
    (root / "shell-conventions.toml").write_text('[bash]\nminimum_version="4.4"\n')
    binary = tmp_path / "selected"
    binary.mkdir()
    (binary / ".nobackup").touch()
    (binary / "bash").symlink_to(TOOLS / "bash44")
    env = {**os.environ, "PATH": f"{binary}:{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", "ok.bash", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "4.4.18" in result.stdout


def test_empty_bats_suite_is_incomplete(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "empty.bats").write_text("#!/usr/bin/env bats\n# No behavioral cases.\n")
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    assert invoke(root, "--full", env=env).returncode == 2
