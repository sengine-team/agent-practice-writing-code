"""check_suppressions.sh flags each rule-violating line and passes the compliant ones."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Final

from conftest import (
    FIXTURES_DIR,
    SHARED_TREE_UMASK,
    SKILL_DIR,
    copy_fixture,
    requires_tools,
)

SCRIPT: Final = SKILL_DIR / "check_suppressions.sh"
_BASH: Final = shutil.which("bash") or "/bin/bash"
# Everything the script may call except rg and clang-tidy, so a test can leave either out.
_BASE_TOOLS: Final = (
    "awk",
    "basename",
    "cat",
    "cut",
    "dirname",
    "git",
    "grep",
    "head",
    "mktemp",
    "rm",
    "sed",
    "sort",
    "tr",
    "uniq",
    "wc",
)
_ENV_KEYS: Final = ("HOME", "LANG", "LC_ALL", "TMPDIR")
_RULE_FILES: Final = {
    "bare_nolint.cpp": ({4: "bare-nolint"}),
    "nolint_no_reason.cpp": ({4: "nolint-no-reason"}),
    "unknown_check.cpp": ({4: "nolint-unknown-check"}),
    "header_pragma.hpp": ({3: "pragma-in-header"}),
    "CMakeLists.txt": ({5: "wno-flag"}),
}
_MISSING_INVARIANT_LINES: Final = (7, 11, 15, 19)


def _tool_path(tmp_path: Path, *extra: str) -> str:
    """A PATH holding symlinks to the base tools and *extra* only."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for tool in (*_BASE_TOOLS, *extra):
        found = shutil.which(tool)
        assert found is not None, f"{tool} is not installed"
        link = bin_dir / tool
        if not link.exists():
            link.symlink_to(found)
    return str(bin_dir)


def _run(
    *args: str,
    cwd: Path,
    path: str | None = None,
) -> subprocess.CompletedProcess[str]:
    env = {key: os.environ[key] for key in _ENV_KEYS if key in os.environ}
    env["PATH"] = os.environ["PATH"] if path is None else path
    return subprocess.run(
        [_BASH, str(SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        env=env,
        umask=SHARED_TREE_UMASK,
    )


def _findings(stdout: str) -> dict[str, dict[int, str]]:
    """``path:line: rule`` lines grouped as {basename: {line: rule}}."""
    found: dict[str, dict[int, str]] = {}
    for line in stdout.splitlines():
        location, _, rule = line.rpartition(": ")
        path, _, number = location.rpartition(":")
        found.setdefault(Path(path).name, {})[int(number)] = rule
    return found


def _alone(name: str, tmp_path: Path) -> Path:
    """A directory holding only the fixture file *name*."""
    alone = tmp_path / "alone"
    alone.mkdir()
    _ = shutil.copyfile(FIXTURES_DIR / "suppressions" / name, alone / name)
    return alone


def _git(root: Path, *args: str) -> None:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr


@requires_tools("rg", "clang-tidy")
def test_each_rule_is_flagged(tmp_path: Path) -> None:
    _ = copy_fixture("suppressions", tmp_path)

    result = _run("suppressions", cwd=tmp_path)

    assert result.returncode == 1, result.stderr
    found = _findings(result.stdout)
    for name, expected in _RULE_FILES.items():
        assert found.get(name) == expected, name
    assert found["missing_invariant.cpp"] == dict.fromkeys(
        _MISSING_INVARIANT_LINES, "missing-invariant"
    )
    assert set(found) == {*_RULE_FILES, "missing_invariant.cpp"}
    assert "suppressions/bare_nolint.cpp:4: bare-nolint" in result.stdout.splitlines()


@requires_tools("rg", "clang-tidy")
def test_compliant_lines_pass(tmp_path: Path) -> None:
    result = _run(str(_alone("compliant.cpp", tmp_path)), cwd=tmp_path)

    assert result.returncode == 0, result.stdout
    assert result.stdout == ""


@requires_tools("rg", "clang-tidy")
def test_valid_alias_name_is_not_flagged(tmp_path: Path) -> None:
    """Known limit: an alias is a real check name, so the script cannot see it will not suppress."""
    result = _run(str(_alone("valid_alias.cpp", tmp_path)), cwd=tmp_path)

    assert result.returncode == 0, result.stdout
    assert result.stdout == ""


@requires_tools("rg", "clang-tidy", "git")
def test_changed_since_ignores_old_lines(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _ = (repo / "old.cpp").write_text(
        "int f(int x) {\n  return x;  // NOLINT\n}\n", encoding="utf-8"
    )
    _git(repo, "init", "-q")
    _git(repo, "add", "old.cpp")
    _git(repo, "commit", "-q", "-m", "base")
    with (repo / "old.cpp").open("a", encoding="utf-8") as handle:
        _ = handle.write("int g(int x) {\n  return x;  // NOLINT\n}\n")
    _ = (repo / "new.cpp").write_text(
        "int h(int x) {\n  return x;  // NOLINT\n}\n", encoding="utf-8"
    )

    everything = _run(".", cwd=repo)
    since = _run("--changed-since", "HEAD", ".", cwd=repo)

    assert _findings(everything.stdout) == {
        "old.cpp": {2: "bare-nolint", 5: "bare-nolint"},
        "new.cpp": {2: "bare-nolint"},
    }
    assert since.returncode == 1
    assert _findings(since.stdout) == {
        "old.cpp": {5: "bare-nolint"},
        "new.cpp": {2: "bare-nolint"},
    }


@requires_tools("rg", "clang-tidy")
def test_changed_since_outside_git_is_a_full_scan_with_a_note(tmp_path: Path) -> None:
    _ = copy_fixture("suppressions", tmp_path)

    result = _run("--changed-since", "HEAD", "suppressions", cwd=tmp_path)

    assert result.returncode == 1
    assert "note:" in result.stderr
    assert "bare_nolint.cpp" in result.stdout


def test_missing_rg_exits_two(tmp_path: Path) -> None:
    _ = copy_fixture("suppressions", tmp_path)

    result = _run("suppressions", cwd=tmp_path, path=_tool_path(tmp_path))

    assert result.returncode == 2
    assert "rg" in result.stderr
    assert result.stdout == ""


@requires_tools("rg")
def test_missing_clang_tidy_skips_only_the_unknown_check_rule(tmp_path: Path) -> None:
    _ = copy_fixture("suppressions", tmp_path)

    result = _run("suppressions", cwd=tmp_path, path=_tool_path(tmp_path, "rg"))

    assert result.returncode == 1
    assert "note:" in result.stderr
    assert "nolint-unknown-check" in result.stderr
    found = _findings(result.stdout)
    assert "unknown_check.cpp" not in found
    assert found["bare_nolint.cpp"] == {4: "bare-nolint"}
    assert found["nolint_no_reason.cpp"] == {4: "nolint-no-reason"}
    assert found["header_pragma.hpp"] == {3: "pragma-in-header"}


@requires_tools("rg", "clang-tidy", "git")
def test_changed_since_finds_lines_in_paths_with_spaces(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    spaced = repo / "sub dir"
    spaced.mkdir(parents=True)
    _ = (spaced / "a b.cpp").write_text("int f() { return 0; }\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    with (spaced / "a b.cpp").open("a", encoding="utf-8") as handle:
        _ = handle.write("int g() { return 0; }  // NOLINT\n")
    _ = (repo / "n w.cpp").write_text(
        "int h() { return 0; }  // NOLINT\n", encoding="utf-8"
    )

    from_dir = _run("--changed-since", "HEAD", "sub dir", cwd=repo)
    from_root = _run("--changed-since", "HEAD", ".", cwd=repo)

    assert from_dir.returncode == 1, from_dir.stderr
    assert _findings(from_dir.stdout) == {"a b.cpp": {2: "bare-nolint"}}
    assert _findings(from_root.stdout) == {
        "a b.cpp": {2: "bare-nolint"},
        "n w.cpp": {1: "bare-nolint"},
    }


def _shim_rg(tmp_path: Path, body: str) -> str:
    """A PATH whose first entry holds an rg shim running *body*."""
    shim_dir = tmp_path / "shim"
    shim_dir.mkdir()
    shim = shim_dir / "rg"
    _ = shim.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    shim.chmod(0o755)
    return f"{shim_dir}{os.pathsep}{os.environ['PATH']}"


@requires_tools("clang-tidy")
def test_rg_without_pcre2_exits_two(tmp_path: Path) -> None:
    _ = copy_fixture("suppressions", tmp_path)
    path = _shim_rg(tmp_path, "exit 2")

    result = _run("suppressions", cwd=tmp_path, path=path)

    assert result.returncode == 2
    assert result.stdout == ""


@requires_tools("clang-tidy")
def test_rg_failing_mid_scan_exits_two_not_clean(tmp_path: Path) -> None:
    _ = copy_fixture("suppressions", tmp_path)
    path = _shim_rg(
        tmp_path, 'case "$1" in --version|--pcre2-version) exit 0;; esac\nexit 2'
    )

    result = _run("suppressions", cwd=tmp_path, path=path)

    assert result.returncode == 2
    assert "rg" in result.stderr
