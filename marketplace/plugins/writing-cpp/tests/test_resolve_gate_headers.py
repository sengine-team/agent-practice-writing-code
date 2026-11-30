"""resolve_gate.sh --run on a named header: which headers are C++, and how each is tidied."""

from __future__ import annotations

import json
import shutil
from typing import TYPE_CHECKING, Final

from conftest import (
    FIXTURES_DIR,
    configure,
    copy_fixture,
    requires_cpp_toolchain,
    requires_tools,
    run_gate,
)

if TYPE_CHECKING:
    from pathlib import Path

# A formatted inline function that modernize-use-nullptr flags: it returns 0 as a pointer.
_NULLPTR_HEADER: Final = """#pragma once

inline const char *nothing() { return 0; }
"""
_CLEAN_HEADER: Final = """#pragma once

inline int answer() { return 42; }
"""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(text, encoding="utf-8")


def _include_from_greeter(project: Path, header: str) -> None:
    source = project / "src" / "greeter.cpp"
    _ = source.write_text(
        f'#include "{header}"\n' + source.read_text(encoding="utf-8"), encoding="utf-8"
    )


def _database_project(tmp_path: Path, header: str, command: str) -> Path:
    """A project whose only compile_commands.json entry is *header*, built with *command*."""
    project = tmp_path / "lone"
    project.mkdir()
    for name in (".clang-tidy", ".clang-format"):
        _ = shutil.copy(FIXTURES_DIR / "clean-cmake" / name, project / name)
    _write(project / "src" / header, _NULLPTR_HEADER)
    entry = {
        "directory": str(project),
        "command": command,
        "file": str(project / "src" / header),
    }
    _ = (project / "compile_commands.json").write_text(
        json.dumps([entry]), encoding="utf-8"
    )
    return project


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_run_header_is_tidied_through_the_including_unit(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    _write(project / "src" / "nothing.hpp", _NULLPTR_HEADER)
    _include_from_greeter(project, "nothing.hpp")
    assert configure(project).returncode == 0

    result = run_gate("--run", str(project), "src/nothing.hpp")

    assert result.returncode == 1, result.stdout + result.stderr
    assert "modernize-use-nullptr" in result.stdout + result.stderr
    assert "note: src/nothing.hpp is tidied through src/greeter.cpp" in result.stdout


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_run_clean_header_exits_zero_through_the_including_unit(
    tmp_path: Path,
) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    assert configure(project).returncode == 0

    result = run_gate("--run", str(project), "src/greeter.hpp")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "tidied through src/greeter.cpp" in result.stdout


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_run_header_nothing_includes_exits_two_with_a_note(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    _write(project / "src" / "orphan.hpp", _CLEAN_HEADER)
    assert configure(project).returncode == 0

    result = run_gate("--run", str(project), "src/orphan.hpp")

    assert result.returncode == 2, result.stdout + result.stderr
    assert "src/orphan.hpp" in result.stdout
    assert "no translation unit in it includes it" in result.stdout


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_run_never_reports_green_when_one_named_header_was_not_checked(
    tmp_path: Path,
) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    _write(project / "src" / "orphan.hpp", _CLEAN_HEADER)
    assert configure(project).returncode == 0

    result = run_gate("--run", str(project), "src/greeter.cpp", "src/orphan.hpp")

    assert result.returncode == 2, result.stdout + result.stderr
    assert "src/orphan.hpp" in result.stderr


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_run_header_the_database_compiles_as_cpp_is_checked_directly(
    tmp_path: Path,
) -> None:
    project = _database_project(
        tmp_path, "lone.h", "clang++ -x c++-header -std=c++20 -c src/lone.h"
    )

    result = run_gate("--run", str(project), "src/lone.h")

    assert result.returncode == 1, result.stdout + result.stderr
    assert "modernize-use-nullptr" in result.stdout + result.stderr


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_run_dot_h_with_only_a_c_entry_is_not_checked_as_cpp(tmp_path: Path) -> None:
    project = _database_project(tmp_path, "lone.h", "clang -x c -c src/lone.h")

    result = run_gate("--run", str(project), "src/lone.h")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "src/lone.h is a .h file with no C++ database entry" in result.stdout
    assert "modernize-use-nullptr" not in result.stdout + result.stderr


def test_run_dot_h_without_a_database_is_not_cpp(tmp_path: Path) -> None:
    project = tmp_path / "c-only"
    _write(project / "include" / "api.h", "int api(void);\n")

    result = run_gate("--run", str(project), "include/api.h")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "is a .h file with no C++ database entry" in result.stdout


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_run_dot_h_beside_a_cpp_file_is_cpp(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    _write(project / "src" / "util.h", _NULLPTR_HEADER)
    _include_from_greeter(project, "util.h")
    assert configure(project).returncode == 0

    result = run_gate("--run", str(project), "src/util.h")

    assert result.returncode == 1, result.stdout + result.stderr
    assert "modernize-use-nullptr" in result.stdout + result.stderr


def test_cpp_file_mode_answers_for_each_kind_of_file(tmp_path: Path) -> None:
    project = tmp_path / "mixed"
    _write(project / "cxx" / "a.cpp", "int a();\n")
    _write(project / "cxx" / "a.h", "int a();\n")
    _write(project / "c" / "b.h", "int b(void);\n")
    _write(project / "c" / "b.c", "int b(void) { return 0; }\n")

    sibling = run_gate("--cpp-file", str(project), "cxx/a.h")
    plain = run_gate("--cpp-file", str(project), "c/b.h")
    hpp = run_gate("--cpp-file", str(project), "c/other.hpp")

    assert sibling.returncode == 0, sibling.stdout + sibling.stderr
    assert plain.returncode == 1, plain.stdout + plain.stderr
    assert hpp.returncode == 0, hpp.stdout + hpp.stderr


def test_cpp_file_mode_reads_the_preset_binary_dir(tmp_path: Path) -> None:
    project = tmp_path / "preset"
    _write(project / "src" / "only.h", "int only();\n")
    _write(
        project / "CMakePresets.json",
        json.dumps(
            {
                "version": 6,
                "configurePresets": [
                    {"name": "dev", "binaryDir": "${sourceDir}/.cache/cfg"}
                ],
            }
        ),
    )
    entry = {
        "directory": str(project),
        "command": "clang++ -c src/only.h",
        "file": str(project / "src" / "only.h"),
    }
    _write(project / ".cache" / "cfg" / "compile_commands.json", json.dumps([entry]))

    result = run_gate("--cpp-file", str(project), "src/only.h")

    assert result.returncode == 0, result.stdout + result.stderr
