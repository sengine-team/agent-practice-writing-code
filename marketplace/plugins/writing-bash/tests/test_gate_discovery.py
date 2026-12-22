"""Shell gate discovery stays read-only and follows project precedence."""

from __future__ import annotations

from typing import TYPE_CHECKING

from test_resolve_gate import fake_env, invoke, project, records

if TYPE_CHECKING:
    from pathlib import Path


def test_explicit_commands_win_over_makefile(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "shell-conventions.toml").write_text(
        '[bash.gate]\nsyntax="owner syntax"\ntest="owner test"\n'
    )
    (root / "Makefile").write_text("syntax:\nformat-check:\nlint:\ntest:\n")
    env, log = fake_env(tmp_path)
    result = invoke(root, env=env)
    assert result.returncode == 0
    assert "source: explicit" in result.stdout
    assert "syntax: owner syntax" in result.stdout
    assert "test: owner test" in result.stdout
    assert not records(log)


def test_runner_check_only_format_and_syntax(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "Makefile").write_text("syntax:\nformat:\nformat-check:\nlint:\ntest:\n")
    env, log = fake_env(tmp_path)
    result = invoke(root, env=env)
    assert result.returncode == 0
    assert "source: makefile" in result.stdout
    assert "format: make format-check" in result.stdout
    assert "syntax: make syntax" in result.stdout
    assert not records(log)


def test_ambiguous_scripts_do_not_fall_through(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "scripts").mkdir()
    for name in ("lint.bash", "lint.sh"):
        path = root / "scripts" / name
        path.write_text("#!/bin/sh\ntouch NEVER\n")
        path.chmod(0o755)
    env, log = fake_env(tmp_path)
    result = invoke(root, env=env)
    assert result.returncode == 2
    assert "candidate:" in result.stdout
    assert "ask:" in result.stdout
    assert "test:" not in result.stdout
    assert not records(log)


def test_just_discovery_is_static_even_when_installed(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "justfile").write_text(
        "value := `touch NEVER`\nsyntax:\n  true\nformat-check:\n  true\nlint:\n  true\ntest:\n  true\n"
    )
    env, log = fake_env(tmp_path)
    tool = tmp_path / "bin/just"
    tool.write_text('#!/bin/sh\nprintf executed >> "' + str(log) + '"\nexit 1\n')
    tool.chmod(0o755)
    result = invoke(root, env=env)
    assert result.returncode == 0, result.stderr + result.stdout
    assert "source: justfile" in result.stdout
    assert not records(log)
    assert not (root / "NEVER").exists()


def test_single_make_gate_runs_once_as_project_test(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "Makefile").write_text("gate:\n\t@touch NEVER\n")
    env, log = fake_env(tmp_path)
    result = invoke(root, env=env)
    assert result.returncode == 0
    assert "test: make gate" in result.stdout
    assert not records(log)


def test_documented_candidate_requires_selection(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "README.md").write_text("# Testing\nRun `bats custom/tests`\n")
    result = invoke(root)
    assert result.returncode == 2
    assert "candidate:" in result.stdout
    assert "ask:" in result.stdout


def test_script_candidate_paths_are_quoted(tmp_path: Path) -> None:
    root = project(tmp_path)
    scripts = root / "scripts"
    scripts.mkdir()
    name = "gate.bash;touch INJECTED"
    path = scripts / name
    path.write_text("#!/bin/bash\nset -euo pipefail\nprintf checked > result\n")
    path.chmod(0o755)
    result = invoke(root)
    assert result.returncode == 0
    assert "test: './scripts/gate.bash;touch INJECTED'" in result.stdout
    assert not (root / "INJECTED").exists()


def test_partial_justfile_is_named_with_its_missing_syntax_recipe(
    tmp_path: Path,
) -> None:
    root = project(tmp_path)
    (root / "justfile").write_text("lint:\n  true\ntest:\n  true\n")
    env, log = fake_env(tmp_path)
    result = invoke(root, env=env)
    assert result.returncode == 0
    assert "source: defaults" in result.stdout
    assert (
        "note: justfile defines lint, test but not syntax, so the justfile gate "
        "is not used; add the missing recipe to use it"
    ) in result.stdout
    assert not records(log)
