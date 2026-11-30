"""Tests for the advisory PostToolUse post_edit.sh hook body."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from typing import TYPE_CHECKING, Final

from conftest import (
    FIXTURES_DIR,
    PLUGIN_DIR,
    SHARED_TREE_UMASK,
    configure,
    copy_fixture,
    requires_tools,
)
from hook_support import (
    POST_EDIT,
    git_init,
    logging_shims,
    make_executable,
    make_repo,
    opt_in,
    path_with,
    requires_hook_toolchain,
)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_BAD_LINE: Final = "int   messy( int a ){return a;}\n"
_NULLPTR_HEADER: Final = "#pragma once\n\ninline const char *nothing() { return 0; }\n"
_CLEAN_HEADER: Final = "#pragma once\n\ninline int answer() { return 42; }\n"


def _post_edit(
    stdin_obj: Mapping[str, object],
    *,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    e = os.environ.copy()
    e["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_DIR)
    if env:
        e.update(env)
    return subprocess.run(
        ["bash", str(POST_EDIT)],
        input=json.dumps(stdin_obj),
        capture_output=True,
        text=True,
        env=e,
        cwd=cwd,
        check=False,
        umask=SHARED_TREE_UMASK,
    )


def _edit(
    target: Path, *, cwd: Path | None = None, env: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return _post_edit({"tool_input": {"file_path": str(target)}}, env=env, cwd=cwd)


def _context(result: subprocess.CompletedProcess[str]) -> str:
    payload = json.loads(result.stdout)
    assert payload["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
    return str(payload["hookSpecificOutput"]["additionalContext"])


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(text, encoding="utf-8")


def _stub_resolver(tmp_path: Path, exit_code: int = 0) -> tuple[Path, Path]:
    """A resolver that logs its arguments, one call per line, and exits *exit_code*."""
    log = tmp_path / "resolver.log"
    stub = make_executable(
        tmp_path / "resolver.sh",
        f'#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> {shlex.quote(str(log))}\nexit {exit_code}\n',
    )
    return stub, log


# --- silence ----------------------------------------------------------------------------------


def test_no_opt_in_silent(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "fail-format", opted_in=False)
    r = _edit(repo / "src" / "greeter.cpp")
    assert r.returncode == 0
    assert r.stdout.strip() == ""


def test_no_opt_in_does_not_mutate_formatting(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "fail-format", opted_in=False)
    target = repo / "src" / "greeter.cpp"
    before = target.read_text(encoding="utf-8")
    r = _edit(target)
    assert r.returncode == 0
    assert target.read_text(encoding="utf-8") == before
    assert "additionalContext" not in r.stdout


def test_non_cpp_path_silent(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "clean-cmake")
    md = repo / "notes.md"
    _write(md, "hello\n")
    r = _edit(md)
    assert r.returncode == 0
    assert r.stdout.strip() == ""
    assert md.read_text(encoding="utf-8") == "hello\n"


def test_cpp_file_outside_any_project_silent(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _ = subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    opt_in(repo)
    loose = repo / "loose.cpp"
    _write(loose, _BAD_LINE)
    r = _edit(loose)
    assert r.returncode == 0
    assert r.stdout.strip() == ""
    assert loose.read_text(encoding="utf-8") == _BAD_LINE


def test_tracked_marker_is_silent_and_changes_nothing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "fail-format", opted_in=False)
    opt_in(repo)
    _ = subprocess.run(
        ["git", "add", "-f", ".claude"], cwd=repo, check=True, capture_output=True
    )
    target = repo / "src" / "greeter.cpp"
    before = target.read_text(encoding="utf-8")
    r = _edit(target)
    assert r.returncode == 0
    assert r.stdout.strip() == ""
    assert target.read_text(encoding="utf-8") == before


# --- the format autofix ------------------------------------------------------------------------


@requires_hook_toolchain
def test_opt_in_bad_format_is_reformatted_and_reported(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "fail-format", configured=True)
    target = repo / "src" / "greeter.cpp"
    before = target.read_text(encoding="utf-8")
    r = _edit(target)
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert target.read_text(encoding="utf-8") != before
    ctx = _context(r)
    assert "Applied format autofix" in ctx
    assert "re-read" in ctx.lower()
    assert "writing-cpp gate" in ctx


@requires_tools("clang-format")
def test_post_edit_formats_one_touched_file_only(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "clean-cmake")
    touched = repo / "src" / "greeter.cpp"
    sibling = repo / "src" / "main.cpp"
    _write(touched, _BAD_LINE)
    _write(sibling, _BAD_LINE)
    stub, _ = _stub_resolver(tmp_path)

    r = _edit(touched, env={"WRITING_CPP_GATE_RESOLVER": str(stub)})

    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert touched.read_text(encoding="utf-8") != _BAD_LINE
    assert sibling.read_text(encoding="utf-8") == _BAD_LINE, (
        "a sibling must not be reformatted"
    )


@requires_tools("clang-format")
def test_no_clang_format_config_means_no_change(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "no-clang-format")
    target = repo / "src" / "greeter.cpp"
    _write(target, _BAD_LINE)
    stub, _ = _stub_resolver(tmp_path)

    r = _edit(target, env={"WRITING_CPP_GATE_RESOLVER": str(stub)})

    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert target.read_text(encoding="utf-8") == _BAD_LINE
    assert "Applied format autofix" not in r.stdout


@requires_tools("clang-format")
def test_style_file_above_the_project_never_reformats(tmp_path: Path) -> None:
    """A .clang-format in an ancestor (such as ~/.clang-format) is not the project's style.

    --run decides the format step from the project root alone, so the autofix must too.
    """
    _write(tmp_path / ".clang-format", "BasedOnStyle: LLVM\nColumnLimit: 100\n")
    repo = make_repo(tmp_path, "no-clang-format")
    target = repo / "src" / "greeter.cpp"
    _write(target, _BAD_LINE)
    stub, _ = _stub_resolver(tmp_path)

    r = _edit(target, env={"WRITING_CPP_GATE_RESOLVER": str(stub)})

    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert target.read_text(encoding="utf-8") == _BAD_LINE
    assert "Applied format autofix" not in r.stdout


@requires_hook_toolchain
def test_opt_in_clean_project_is_silent(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "clean-cmake", configured=True)
    target = repo / "src" / "greeter.cpp"
    before = target.read_text(encoding="utf-8")
    r = _edit(target)
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert target.read_text(encoding="utf-8") == before
    assert r.stdout.strip() == ""


@requires_hook_toolchain
def test_opt_in_tidy_finding_is_reported_not_modified(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "fail-tidy", configured=True)
    target = repo / "src" / "greeter.cpp"
    before = target.read_text(encoding="utf-8")
    r = _edit(target)
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert target.read_text(encoding="utf-8") == before, (
        "tidy findings are never auto-fixed"
    )
    ctx = _context(r)
    assert "Remaining diagnostics" in ctx
    assert "modernize-use-nullptr" in ctx
    assert "Applied format autofix" not in ctx


def test_unrunnable_clang_format_exits_zero_silently(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "clean-cmake")
    target = repo / "src" / "greeter.cpp"
    _write(target, _BAD_LINE)
    shim_dir = tmp_path / "broken"
    shim_dir.mkdir()
    _ = make_executable(shim_dir / "clang-format", "#!/bin/sh\nexit 1\n")
    stub, log = _stub_resolver(tmp_path)

    r = _edit(
        target,
        env={"PATH": path_with(shim_dir), "WRITING_CPP_GATE_RESOLVER": str(stub)},
    )

    assert r.returncode == 0
    assert r.stdout.strip() == ""
    assert target.read_text(encoding="utf-8") == _BAD_LINE
    assert not log.exists(), "the resolver must not run without a working clang-format"


# --- the resolver call --------------------------------------------------------------------------


@requires_tools("clang-format")
def test_post_edit_calls_resolver_run_mode(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "clean-cmake")
    target = repo / "src" / "greeter.cpp"
    stub, log = _stub_resolver(tmp_path)

    r = _edit(target, env={"WRITING_CPP_GATE_RESOLVER": str(stub)})

    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    calls = log.read_text(encoding="utf-8").splitlines()
    assert calls == [f"--run {repo.resolve()} {target.resolve()}"]


@requires_tools("clang-format")
def test_resolver_exit_two_without_a_format_change_is_silent(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "clean-cmake")
    stub, _ = _stub_resolver(tmp_path, exit_code=2)
    r = _edit(
        repo / "src" / "greeter.cpp", env={"WRITING_CPP_GATE_RESOLVER": str(stub)}
    )
    assert r.returncode == 0
    assert r.stdout.strip() == ""


@requires_hook_toolchain
def test_post_edit_never_invokes_cmake_ninja_make_or_ctest(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "fail-ctest", configured=True)
    bin_dir, log = _logged_tools(tmp_path)
    target = repo / "src" / "greeter.cpp"
    _write(
        target, (repo / "src" / "greeter.cpp").read_text(encoding="utf-8") + _BAD_LINE
    )

    r = _edit(target, env={"PATH": path_with(bin_dir)})

    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert "Applied format autofix" in r.stdout, "the hook must have run its checks"
    assert not log.exists() or log.read_text(encoding="utf-8") == ""
    assert not (repo / "build" / "test_greeter").exists()


@requires_hook_toolchain
def test_logging_shims_see_the_stop_hook_build(tmp_path: Path) -> None:
    """Companion to the never-invokes test: the same shims do record a real build."""
    repo = make_repo(tmp_path, "clean-cmake")
    bin_dir, log = _logged_tools(tmp_path)
    touch = {
        "session_id": "s",
        "tool_input": {"file_path": str(repo / "src" / "greeter.cpp")},
    }
    state = tmp_path / "touch-state"
    env = {
        **os.environ,
        "PATH": path_with(bin_dir),
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(state),
    }
    _ = subprocess.run(
        [
            "python3",
            str(PLUGIN_DIR / "hooks" / "common" / "cpp_touch_ledger.py"),
            "record",
            str(repo),
        ],
        input=json.dumps(touch),
        text=True,
        env=env,
        check=True,
    )

    done = subprocess.run(
        ["bash", str(PLUGIN_DIR / "hooks" / "common" / "coarse_check.sh")],
        input=json.dumps({"session_id": "s"}),
        capture_output=True,
        text=True,
        env=env,
        cwd=repo,
        check=False,
        umask=SHARED_TREE_UMASK,
    )

    assert done.returncode == 0, done.stderr
    calls = log.read_text(encoding="utf-8")
    assert "cmake -S . -B build/gate" in calls
    assert "ctest" not in calls, "the Stop hook runs the lint line, never ctest"


def _logged_tools(tmp_path: Path) -> tuple[Path, Path]:
    real = {
        name: shutil.which(name) or "" for name in ("cmake", "ninja", "make", "ctest")
    }
    bin_dir = logging_shims(tmp_path, ("cmake", "ninja", "make", "ctest"), real)
    return bin_dir, tmp_path / "calls.log"


# --- headers ------------------------------------------------------------------------------------


def test_header_in_project_without_cpp_translation_unit_is_ignored(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "cproj"
    _write(
        repo / "CMakeLists.txt",
        "cmake_minimum_required(VERSION 3.25)\nproject(c LANGUAGES C)\n",
    )
    _write(repo / ".clang-format", "BasedOnStyle: LLVM\nColumnLimit: 100\n")
    header = repo / "include" / "api.h"
    _write(header, "int   api(  int a );\n")
    _write(repo / "src" / "api.c", "int api(int a) { return a; }\n")
    entry = {
        "directory": str(repo),
        "command": "cc -c src/api.c",
        "file": str(repo / "src" / "api.c"),
    }
    _write(repo / "compile_commands.json", json.dumps([entry]))
    git_init(repo)
    opt_in(repo)

    r = _edit(header)

    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert r.stdout.strip() == ""
    assert header.read_text(encoding="utf-8") == "int   api(  int a );\n", (
        "a C header is not reflowed"
    )


@requires_hook_toolchain
def test_header_with_cpp_entry_in_database_is_checked(tmp_path: Path) -> None:
    repo = tmp_path / "lone"
    repo.mkdir()
    for name in (".clang-tidy", ".clang-format"):
        _ = shutil.copy(FIXTURES_DIR / "clean-cmake" / name, repo / name)
    header = repo / "src" / "lone.h"
    _write(header, "#pragma once\n\ninline const char *nothing() {   return 0; }\n")
    entry = {
        "directory": str(repo),
        "command": "clang++ -x c++-header -std=c++20 -c src/lone.h",
        "file": str(header),
    }
    _write(repo / "compile_commands.json", json.dumps([entry]))
    git_init(repo)
    opt_in(repo)

    r = _edit(header)

    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    ctx = _context(r)
    assert "Applied format autofix" in ctx
    assert "modernize-use-nullptr" in ctx


@requires_hook_toolchain
def test_header_tidied_through_including_tu(tmp_path: Path) -> None:
    repo = copy_fixture("clean-cmake", tmp_path)
    header = repo / "src" / "nothing.hpp"
    _write(header, _NULLPTR_HEADER)
    source = repo / "src" / "greeter.cpp"
    _write(source, '#include "nothing.hpp"\n' + source.read_text(encoding="utf-8"))
    assert configure(repo).returncode == 0
    git_init(repo)
    opt_in(repo)

    r = _edit(header)

    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    ctx = _context(r)
    assert "modernize-use-nullptr" in ctx
    assert "tidied through src/greeter.cpp" in ctx


@requires_hook_toolchain
def test_header_without_including_tu_skips_with_note(tmp_path: Path) -> None:
    repo = copy_fixture("clean-cmake", tmp_path)
    header = repo / "src" / "orphan.hpp"
    _write(header, "#pragma once\ninline int   answer(){ return 42; }\n")
    assert configure(repo).returncode == 0
    git_init(repo)
    opt_in(repo)

    r = _edit(header)

    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    ctx = _context(r)
    assert "Applied format autofix" in ctx
    assert "could not run" in ctx
    assert "no translation unit in it includes it" in ctx


@requires_hook_toolchain
def test_unincluded_header_that_needs_no_format_change_is_silent(
    tmp_path: Path,
) -> None:
    repo = copy_fixture("clean-cmake", tmp_path)
    header = repo / "src" / "orphan.hpp"
    _write(header, _CLEAN_HEADER)
    assert configure(repo).returncode == 0
    git_init(repo)
    opt_in(repo)

    r = _edit(header)

    assert r.returncode == 0
    assert r.stdout.strip() == ""


@requires_hook_toolchain
def test_database_found_in_preset_binary_dir(tmp_path: Path) -> None:
    repo = copy_fixture("fail-tidy", tmp_path)
    _write(
        repo / "CMakePresets.json",
        json.dumps(
            {
                "version": 6,
                "configurePresets": [
                    {"name": "dev", "binaryDir": "${sourceDir}/.cache/cfg"}
                ],
            }
        ),
    )
    done = subprocess.run(
        [
            "cmake",
            "-S",
            ".",
            "-B",
            ".cache/cfg",
            "-G",
            "Ninja",
            "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
            "-DCMAKE_CXX_COMPILER=clang++",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        umask=SHARED_TREE_UMASK,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert not (repo / "build").exists()
    git_init(repo)
    opt_in(repo)

    r = _edit(repo / "src" / "greeter.cpp")

    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert "modernize-use-nullptr" in _context(r)


# --- has_cpp_config.sh --------------------------------------------------------------------------


_HAS_CONFIG: Final = PLUGIN_DIR / "hooks" / "common" / "has_cpp_config.sh"


def _has_config(
    path: Path, bound: Path | None = None
) -> subprocess.CompletedProcess[str]:
    args = ["bash", str(_HAS_CONFIG), str(path)]
    if bound is not None:
        args.append(str(bound))
    return subprocess.run(args, capture_output=True, text=True, check=False)


def test_has_cpp_config_prints_the_topmost_build_root_inside_the_bound(
    tmp_path: Path,
) -> None:
    _write(tmp_path / "CMakeLists.txt", "project(x)\n")
    _write(tmp_path / "sub" / "CMakeLists.txt", "project(y)\n")
    _write(tmp_path / "sub" / "src" / ".clang-tidy", "Checks: ''\n")
    source = tmp_path / "sub" / "src" / "a.cpp"
    _write(source, "int a;\n")

    bounded = _has_config(source, tmp_path)
    unbounded = _has_config(source)

    assert bounded.stdout.strip() == str(tmp_path)
    assert unbounded.stdout.strip() == str(tmp_path / "sub" / "src")


def test_has_cpp_config_finds_each_marker(tmp_path: Path) -> None:
    for marker in (
        "CMakeLists.txt",
        "compile_commands.json",
        ".clang-tidy",
        ".clang-format",
        "meson.build",
    ):
        project = tmp_path / marker.strip(".")
        _write(project / marker, "")
        _write(project / "src" / "a.cpp", "")
        done = _has_config(project / "src" / "a.cpp", project)
        assert done.returncode == 0, marker
        assert done.stdout.strip() == str(project), marker


def test_has_cpp_config_prints_nothing_without_a_marker(tmp_path: Path) -> None:
    source = tmp_path / "src" / "a.cpp"
    _write(source, "int a;\n")
    done = _has_config(source, tmp_path)
    assert done.returncode == 1
    assert done.stdout == ""


@requires_tools("clang-format")
def test_resolver_without_exec_bit_still_runs(tmp_path: Path) -> None:
    """The hook runs the resolver through bash, so a dropped exec bit cannot drop the tidy pass."""
    repo = make_repo(tmp_path, "clean-cmake")
    target = repo / "src" / "greeter.cpp"
    stub, log = _stub_resolver(tmp_path)
    stub.chmod(0o644)

    r = _edit(target, env={"WRITING_CPP_GATE_RESOLVER": str(stub)})

    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"--run {repo.resolve()} {target.resolve()}"
    ]


def test_post_edit_avoids_bash4_array_builtins() -> None:
    script = POST_EDIT.read_text(encoding="utf-8")

    assert "mapfile" not in script
    assert "readarray" not in script
