"""Shell discovery is static and project declarations win."""

from __future__ import annotations

from typing import TYPE_CHECKING

from test_resolve_gate import fake_env, invoke, project, records

if TYPE_CHECKING:
    from pathlib import Path


def test_explicit_precedence(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "shell-conventions.toml").write_text(
        '[posix.gate]\nsyntax="owner syntax"\ntest="owner test"\n'
    )
    (root / "Makefile").write_text("syntax:\nformat-check:\nlint:\ntest:\n")
    env, log = fake_env(tmp_path)
    result = invoke(root, env=env)
    assert result.returncode == 0
    assert "source: explicit" in result.stdout
    assert "syntax: owner syntax" in result.stdout
    assert not records(log)


def test_make_check_only_format(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "Makefile").write_text("syntax:\nformat:\nformat-check:\nlint:\ntest:\n")
    env, log = fake_env(tmp_path)
    result = invoke(root, env=env)
    assert result.returncode == 0
    assert "format: make format-check" in result.stdout
    assert not records(log)


def test_ambiguous_scripts_require_selection(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "scripts").mkdir()
    for name in ("lint.sh", "lint.bash"):
        path = root / "scripts" / name
        path.write_text("#!/bin/sh\ntouch NEVER\n")
        path.chmod(0o755)
    env, log = fake_env(tmp_path)
    result = invoke(root, env=env)
    assert result.returncode == 2
    assert "ask:" in result.stdout
    assert not records(log)


def test_static_just_discovery(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "justfile").write_text(
        "x := `touch NEVER`\nsyntax:\n  true\nformat-check:\n  true\nlint:\n  true\ntest:\n  true\n"
    )
    env, log = fake_env(tmp_path)
    path = tmp_path / "bin/just"
    path.write_text("#!/bin/sh\ntouch NEVER\n")
    path.chmod(0o755)
    result = invoke(root, env=env)
    assert result.returncode == 0
    assert "source: justfile" in result.stdout
    assert not (root / "NEVER").exists()
    assert not records(log)


def test_discovered_gate_path_quoted(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "scripts").mkdir()
    path = root / "scripts/gate.sh;touch NEVER"
    path.write_text("#!/bin/sh\nset -eu\n:\n")
    path.chmod(0o755)
    result = invoke(root)
    assert result.returncode == 0
    assert "test: './scripts/gate.sh;touch NEVER'" in result.stdout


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
