"""Regressions for the joint shell-plugin review's three findings."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from bash_hook_support import event, fake_gate, setup_repo
from bash_hook_support import invoke as hook_invoke
from shell_support import ShellConfig, classify_file, discover_files
from test_resolve_gate import GOOD, TOOLS, fake_env, invoke, project, records

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("filename", "contents", "source", "recipe"),
    [
        ("justfile", "gate:\n  exit 42\n", "justfile", "just gate"),
        ("justfile", "check:\n  exit 42\n", "justfile", "just check"),
        ("justfile", "syntax:\nlint:\ntest:\n", "justfile", "just test"),
        ("Makefile", "gate:\n\texit 42\n", "makefile", "make gate"),
        ("Makefile", "syntax:\nlint:\ntest:\n", "makefile", "make test"),
        ("mise.toml", '[tasks]\ngate="exit 42"\n', "mise", "mise run gate"),
        (
            "mise.toml",
            '[tasks]\nsyntax="x"\nlint="x"\ntest="x"\n',
            "mise",
            "mise run test",
        ),
        (
            "Taskfile.yml",
            "version: '3'\ntasks:\n  gate:\n    cmds: [exit 42]\n",
            "task",
            "task gate",
        ),
        (
            "Taskfile.yml",
            "version: '3'\ntasks:\n  syntax:\n  lint:\n  test:\n",
            "task",
            "task test",
        ),
    ],
)
def test_missing_shell_runner_preserves_project_gate(
    tmp_path: Path, filename: str, contents: str, source: str, recipe: str
) -> None:
    root = project(tmp_path)
    (root / filename).write_text(contents)
    env, log = fake_env(tmp_path, missing="make")
    result = invoke(root, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"source: {source}" in result.stdout
    assert f"test: {recipe}" in result.stdout
    assert "not installed" in result.stdout
    assert "source: defaults" not in result.stdout
    assert not records(log)


def _without_project_runners(tmp_path: Path) -> dict[str, str]:
    binary = tmp_path / "real-bin"
    binary.mkdir()
    (binary / ".nobackup").touch()
    for name in (
        "python3",
        "git",
        "bash",
        "sh",
        "shfmt",
        "shellcheck",
        "bats",
        "dash",
        "busybox",
        "shellspec",
        "env",
        "dirname",
        "readlink",
        "cat",
        "mkdir",
        "mktemp",
        "rm",
        "head",
        "sed",
        "grep",
        "sort",
        "cut",
        "tr",
        "wc",
        "uname",
        "tput",
        "date",
        "sleep",
        "find",
        "basename",
        "rmdir",
        "cksum",
        "ln",
        "cp",
        "mv",
        "tail",
        "nl",
        "uniq",
        "expr",
        "ls",
        "touch",
        "chmod",
        "awk",
        "realpath",
    ):
        executable = shutil.which(name, path=f"{TOOLS}:{os.environ['PATH']}")
        assert executable, f"INCOMPLETE: real {name} required"
        (binary / name).symlink_to(executable)
    return {**os.environ, "PATH": str(binary)}


@pytest.mark.parametrize(
    ("filename", "contents", "recipe"),
    [
        ("justfile", "gate:\n  exit 42\n", "test: just gate"),
        ("justfile", "syntax:\nlint:\ntest:\n", "syntax: just syntax"),
        ("Makefile", "gate:\n\texit 42\n", "test: make gate"),
        ("Makefile", "syntax:\nlint:\ntest:\n", "syntax: make syntax"),
        ("mise.toml", '[tasks]\ngate="exit 42"\n', "test: mise run gate"),
        (
            "mise.toml",
            '[tasks]\nsyntax="x"\nlint="x"\ntest="x"\n',
            "syntax: mise run syntax",
        ),
        (
            "Taskfile.yml",
            "version: '3'\ntasks:\n  syntax:\n  lint:\n  test:\n",
            "syntax: task syntax",
        ),
        (
            "Taskfile.yml",
            "version: '3'\ntasks:\n  gate:\n    cmds: [exit 42]\n",
            "test: task gate",
        ),
    ],
)
def test_missing_runner_cannot_turn_full_into_default_success(
    tmp_path: Path, filename: str, contents: str, recipe: str
) -> None:
    root = project(tmp_path)
    (root / "ok.bash").write_text(GOOD)
    (root / "suite.bats").write_text(
        '#!/usr/bin/env bats\n@test "passes" {\n\ttrue\n}\n'
    )
    env = _without_project_runners(tmp_path)
    baseline = invoke(root, "--full", env=env)
    assert baseline.returncode == 0, baseline.stdout + baseline.stderr
    (root / filename).write_text(contents)
    result = invoke(root, "--full", env=env)
    assert result.returncode == 2, result.stdout + result.stderr
    assert recipe in result.stdout


@pytest.mark.parametrize(
    ("name", "body", "dialect"),
    [
        (
            "generator",
            "#!/bin/bash\nset -euo pipefail\ncat <<'EOF'\n# shellcheck shell=sh\nEOF\n",
            "bash",
        ),
        (
            "portable",
            "#!/bin/sh\nset -eu\ncat <<'EOF'\n# shellcheck shell=bash\nEOF\n",
            "posix",
        ),
        (
            "quoted",
            "#!/bin/bash\nset -euo pipefail\nprintf '%s\n' '\n# shellcheck shell=sh\n'\n",
            "bash",
        ),
        ("README.md", "```sh\n# shellcheck shell=sh\n```\n", "unknown"),
        ("README.md", "# shellcheck shell=sh\n\nText\n", "unknown"),
        ("notes.mdx", "# shellcheck shell=bash\n", "unknown"),
        ("notes.rst", "# shellcheck shell=sh\n", "unknown"),
        ("notes.txt", "# shellcheck shell=bash\n", "unknown"),
        ("module.py", "# shellcheck shell=sh\nprint('example')\n", "unknown"),
        ("library", "# library\n\n# shellcheck shell=sh\nhelper() { :; }\n", "posix"),
        ("library.sh", "# shellcheck shell=bash\nhelper() { :; }\n", "bash"),
        ("late.sh", ":\n# shellcheck shell=sh\n", "unknown"),
        ("conflict", "#!/bin/bash\n# shellcheck shell=sh\n", "unknown"),
        ("actual.md", "#!/bin/sh\n# shellcheck shell=sh\n", "posix"),
    ],
)
def test_only_genuine_candidate_header_directives_affect_ownership(
    tmp_path: Path, name: str, body: str, dialect: str
) -> None:
    root = project(tmp_path)
    path = root / name
    path.write_text(body)
    assert classify_file(root, path, ShellConfig()).dialect == dialect
    result = invoke(root, "--classify", name)
    assert result.returncode == (2 if dialect == "unknown" else 0)
    configured = ShellConfig(files=((name, "bash"),))
    assert classify_file(root, path, configured).dialect == "bash"


def test_document_directive_does_not_enter_discovery(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "README.md").write_text("# shellcheck shell=sh\n")
    (root / "ok.bash").write_text(GOOD)
    assert {path.name for path in discover_files(root)} == {"ok.bash"}


def test_real_embedded_directive_is_data_during_static_checks(tmp_path: Path) -> None:
    root = project(tmp_path)
    path = root / "generator"
    path.write_text(GOOD + "cat <<'EOF'\n# shellcheck shell=sh\nEOF\ntouch NEVER\n")
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", path.name, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "lint: 'generator': status 0" in result.stdout
    assert not (root / "NEVER").exists()


@pytest.mark.parametrize("host", ["claude", "codex", "grok"])
@pytest.mark.parametrize("document", [False, True])
def test_embedded_directive_hook_ownership(
    tmp_path: Path, host: str, document: bool
) -> None:
    root, env = setup_repo(tmp_path)
    path = root / ("README.md" if document else "generator")
    body = (
        "# shellcheck shell=bash\n"
        if document
        else GOOD + "cat <<'EOF'\n# shellcheck shell=sh\nEOF\n"
    )
    path.write_text(body)
    log = fake_gate(tmp_path, env)
    script = "post_edit.sh" if host == "claude" else f"{host}_post_edit.sh"
    payload = (
        event(path)
        if host != "grok"
        else {"sessionId": "session", "toolInput": {"filePath": str(path)}}
    )
    result = hook_invoke(root, env, script, payload)
    assert result.returncode == 0
    assert log.exists() is (not document), result.stdout + result.stderr
    if not document:
        assert "--full" not in log.read_text()
    assert not (root / "NEVER").exists()


@pytest.mark.parametrize(
    "query",
    [
        "set",
        "set -o",
        "set +o",
        "shopt",
        "shopt -q nullglob",
        "shopt -p nullglob",
        "shopt nullglob",
        "shopt -qo nounset",
        "shopt -s",
        "shopt -u",
        "command set +o",
        "command -p -- shopt -q nullglob",
        "builtin shopt -q nullglob",
        "builtin -- set -o",
        "command builtin shopt -q nullglob",
        "command -v set",
        "command -V shopt",
    ],
)
def test_real_library_option_queries_preserve_caller_flags(
    tmp_path: Path, query: str
) -> None:
    root = project(tmp_path)
    path = root / "lib.bash"
    body = f"if {query} >/dev/null; then\n\t:\nfi\n"
    path.write_text(body)
    (root / "shell-conventions.toml").write_text('[bash]\nlibraries=["lib.bash"]\n')
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", path.name, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    for options in ("+eu; shopt -u nullglob", "-eu; shopt -s nullglob"):
        child = subprocess.run(
            [
                "bash",
                "-c",
                "set "
                + options
                + '; before=$-; before_o=$(set +o); before_shopt=$(shopt -p) || :; . "$1"; [ "$before" = "$-" ] && [ "$before_o" = "$(set +o)" ] && [ "$before_shopt" = "$(shopt -p)" ]',
                "library-test",
                str(path),
            ],
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        assert child.returncode == 0, child.stdout + child.stderr


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ("set +e\n", 1),
        ("if true; then command -- set +u; fi\n", 1),
        ("command command set -e\n", 1),
        ('set "${OPTIONS:-+e}"\n', 2),
        ('command "${BUILTIN:-set}" +e\n', 2),
        ("command eval 'set +e'\n", 2),
        ("shopt -sq nullglob\n", 1),
        ("builtin -- shopt -u nullglob\n", 1),
        ('shopt -q "${OPTION:-nullglob}"\n', 2),
        ("builtin eval 'set +e'\n", 2),
    ],
)
def test_library_mutations_and_dynamic_wrappers_stay_rejected(
    tmp_path: Path, body: str, status: int
) -> None:
    root = project(tmp_path)
    (root / "lib.bash").write_text(body)
    (root / "shell-conventions.toml").write_text('[bash]\nlibraries=["lib.bash"]\n')
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", "lib.bash", env=env)
    assert result.returncode == status, result.stdout + result.stderr
    assert f"library caller-option check status {status}" in result.stdout
