"""resolve_gate.sh resolves the C++ gate, checks read-only with --run and runs it with --full."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from typing import TYPE_CHECKING, Final

import pytest
from conftest import (
    FIXTURES_DIR,
    SHARED_TREE_UMASK,
    configure,
    copy_fixture,
    env_with_path,
    parsed,
    requires_cpp_toolchain,
    requires_tools,
    run_gate,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

_DEFAULTS_NOTE: Final = "no project gate found; using defaults"
_GENERIC_CONFIGURE: Final = (
    "cmake -S . -B build/gate -G Ninja -DCMAKE_EXPORT_COMPILE_COMMANDS=ON "
    "-DCMAKE_CXX_COMPILER=clang++"
)
_LOGGED: Final = ("cmake", "ninja", "make", "ctest")


def _logging_shims(tmp_path: Path) -> tuple[Path, Path]:
    """A bin dir whose cmake, ninja, make and ctest log each call, then run the real tool."""
    bin_dir = tmp_path / "shims"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    for name in _LOGGED:
        real = shutil.which(name)
        assert real is not None, name
        shim = bin_dir / name
        _ = shim.write_text(
            f'#!/bin/sh\necho "{name} $*" >> "{log}"\nexec "{real}" "$@"\n',
            encoding="utf-8",
        )
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return bin_dir, log


def _shimmed_env(bin_dir: Path) -> dict[str, str]:
    return env_with_path(f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


def _log_text(log: Path) -> str:
    return log.read_text(encoding="utf-8") if log.exists() else ""


# --- --run and --full exit codes -------------------------------------------------------------


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_clean_fixture_exits_zero_in_both_modes(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    assert configure(project).returncode == 0

    run = run_gate("--run", str(project))
    full = run_gate("--full", str(project))

    assert run.returncode == 0, run.stdout + run.stderr
    assert full.returncode == 0, full.stdout + full.stderr


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_format_violation_exits_one_in_run(tmp_path: Path) -> None:
    project = copy_fixture("fail-format", tmp_path)
    assert configure(project).returncode == 0

    result = run_gate("--run", str(project))

    assert result.returncode == 1, result.stdout + result.stderr
    assert "clang-format-violations" in result.stdout + result.stderr


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_tidy_violation_exits_one_in_run(tmp_path: Path) -> None:
    project = copy_fixture("fail-tidy", tmp_path)
    assert configure(project).returncode == 0

    result = run_gate("--run", str(project), "src/greeter.cpp")

    assert result.returncode == 1, result.stdout + result.stderr
    assert "modernize-use-nullptr" in result.stdout + result.stderr


@requires_cpp_toolchain
@requires_tools("run-clang-tidy", "make")
def test_run_never_builds_or_runs_tests(tmp_path: Path) -> None:
    project = copy_fixture("fail-ctest", tmp_path)
    assert configure(project).returncode == 0
    bin_dir, log = _logging_shims(tmp_path)

    result = run_gate("--run", str(project), env=_shimmed_env(bin_dir))

    assert result.returncode == 0, result.stdout + result.stderr
    assert _log_text(log) == ""
    assert not (project / "build" / "test_greeter").exists()


@requires_cpp_toolchain
@requires_tools("run-clang-tidy", "make")
def test_full_invokes_the_shims(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    bin_dir, log = _logging_shims(tmp_path)

    result = run_gate("--full", str(project), env=_shimmed_env(bin_dir))

    assert result.returncode == 0, result.stdout + result.stderr
    calls = _log_text(log)
    assert "cmake -S . -B build/gate" in calls
    assert "ctest --test-dir build/gate" in calls


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_full_exits_one_on_failing_ctest(tmp_path: Path) -> None:
    project = copy_fixture("fail-ctest", tmp_path)

    result = run_gate("--full", str(project))

    assert result.returncode == 1, result.stdout + result.stderr
    assert "ctest" in result.stdout + result.stderr


@requires_cpp_toolchain
def test_missing_tool_exits_two(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    assert configure(project).returncode == 0
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("bash", "python3", "git", "sed", "grep", "head", "cat", "dirname"):
        found = shutil.which(name)
        assert found is not None, name
        (bin_dir / name).symlink_to(found)
    env = env_with_path(str(bin_dir))

    run = run_gate("--run", str(project), env=env)
    full = run_gate("--full", str(project), env=env)

    assert run.returncode == 2, run.stdout + run.stderr
    assert "clang-tidy" in run.stderr
    assert full.returncode == 2, full.stdout + full.stderr


@requires_tools("clang-format", "clang-tidy", "run-clang-tidy")
def test_run_exits_two_without_compile_database(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)

    result = run_gate("--run", str(project))

    assert result.returncode == 2
    assert "compile_commands.json" in result.stdout + result.stderr


# --- print mode: generic defaults -------------------------------------------------------------


def test_generic_defaults_start_with_a_configure_step(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)

    result = run_gate(str(project))

    assert result.returncode == 0, result.stderr
    found = parsed(result.stdout)
    assert found["source"] == ["cmake"]
    lint = found["lint"][0]
    assert lint.startswith(_GENERIC_CONFIGURE)
    configure_step, build_step, *tidy_steps = lint.split(" && ")
    assert "-DCMAKE_COMPILE_WARNING_AS_ERROR=ON" in configure_step
    assert build_step == "cmake --build build/gate"
    assert tidy_steps
    assert all(
        step.startswith("run-clang-tidy -p build/gate -quiet") for step in tidy_steps
    )
    assert found["test"] == [
        "ctest --test-dir build/gate --output-on-failure --no-tests=error"
    ]
    assert found["format"][0].startswith("clang-format --dry-run -Werror ")
    assert "src/greeter.hpp" in found["format"][0]
    assert _DEFAULTS_NOTE in found["note"]


def test_generic_configure_uses_clang_plus_plus_and_rejects_gcc_database(
    tmp_path: Path,
) -> None:
    project = copy_fixture("gcc-database", tmp_path)

    result = run_gate(str(project))

    found = parsed(result.stdout)
    assert "-DCMAKE_CXX_COMPILER=clang++" in found["lint"][0]
    gcc_note = next(note for note in found["note"] if "GCC-only" in note)
    assert "-fconcepts-diagnostics-depth=2" in gcc_note


@requires_tools("clang-tidy")
def test_run_rejects_gcc_database(tmp_path: Path) -> None:
    project = copy_fixture("gcc-database", tmp_path)

    run = run_gate("--run", str(project))

    assert run.returncode == 2
    assert "GCC-only" in run.stdout + run.stderr


# --- print mode: presets ------------------------------------------------------------------------


@requires_tools("ctest")
def test_unconfigured_preset_never_reports_green(tmp_path: Path) -> None:
    project = copy_fixture("unconfigured-presets", tmp_path)

    found = parsed(run_gate(str(project)).stdout)
    run = run_gate("--run", str(project))
    printed_test = subprocess.run(
        ["bash", "-c", found["test"][0]],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
        umask=SHARED_TREE_UMASK,
    )

    assert found["source"] == ["cmake-preset"]
    assert found["test"] == ["ctest --preset gate --no-tests=error"]
    assert run.returncode == 2
    assert printed_test.returncode != 0


def test_preset_names_are_read_not_guessed(tmp_path: Path) -> None:
    project = copy_fixture("presets", tmp_path)

    unnamed = parsed(run_gate(str(project)).stdout)
    _ = (project / "cpp-conventions.toml").write_text(
        '[gate]\nconfigure_preset = "dev-debug"\nbuild_preset = "dev-debug"\n'
        'test_preset = "dev-debug"\n',
        encoding="utf-8",
    )
    named = parsed(run_gate(str(project)).stdout)

    candidates = "\n".join(unnamed["candidate"])
    assert "dev-debug" in candidates
    assert "release" in candidates
    assert "hidden-base" not in candidates
    assert "lint" not in unnamed
    assert "ask" in unnamed
    lint = named["lint"][0]
    assert lint.startswith(
        "cmake --preset dev-debug && cmake --build --preset dev-debug && "
        "run-clang-tidy -p build/dev-debug -quiet"
    )
    assert named["test"] == ["ctest --preset dev-debug --no-tests=error"]
    for guess in (
        "--preset gate",
        "--preset default",
        "--preset release",
        "--preset ci",
    ):
        assert guess not in lint


def test_ambiguous_presets_print_ask_and_no_commands(tmp_path: Path) -> None:
    project = copy_fixture("ambiguous-presets", tmp_path)

    result = run_gate(str(project))

    assert result.returncode == 0, result.stderr
    found = parsed(result.stdout)
    for role in ("format", "lint", "test"):
        assert role not in found
    candidates = "\n".join(found["candidate"])
    assert "test preset debug" in candidates
    assert "test preset release" in candidates
    assert "configure_preset" in found["ask"][0]
    assert _DEFAULTS_NOTE not in found.get("note", [])


def test_gate_table_names_presets(tmp_path: Path) -> None:
    project = copy_fixture("ambiguous-presets", tmp_path)
    _ = (project / "cpp-conventions.toml").write_text(
        '[gate]\nconfigure_preset = "release"\nbuild_preset = "release"\n'
        'test_preset = "release"\n',
        encoding="utf-8",
    )
    _ = (project / "Makefile").write_text(
        "lint:\n\t@true\ntest:\n\t@true\n", encoding="utf-8"
    )

    found = parsed(run_gate(str(project)).stdout)

    assert found["source"] == ["explicit"]
    assert found["lint"][0].startswith(
        "cmake --preset release -DCMAKE_EXPORT_COMPILE_COMMANDS=ON && "
        "cmake --build --preset release && run-clang-tidy -p build/release -quiet"
    )
    assert found["test"] == ["ctest --preset release --no-tests=error"]
    assert "ask" not in found


def test_gate_table_naming_a_missing_preset_is_an_error(tmp_path: Path) -> None:
    project = copy_fixture("ambiguous-presets", tmp_path)
    _ = (project / "cpp-conventions.toml").write_text(
        '[gate]\nconfigure_preset = "gate"\nbuild_preset = "gate"\ntest_preset = "gate"\n',
        encoding="utf-8",
    )

    result = run_gate(str(project))

    assert result.returncode == 2
    assert "gate" in result.stderr


# --- print mode: what is reported and what is skipped -----------------------------------------


def test_ci_files_are_candidates_with_a_local_may_differ_note(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    workflow = project / ".github" / "workflows" / "ci.yml"
    workflow.parent.mkdir(parents=True)
    _ = workflow.write_text(
        "jobs:\n  build:\n    steps:\n      - run: cmake --build build\n",
        encoding="utf-8",
    )
    _ = (project / ".gitlab-ci.yml").write_text("stages: [x]\n", encoding="utf-8")

    found = parsed(run_gate(str(project)).stdout)

    candidates = "\n".join(found["candidate"])
    assert ".github/workflows/ci.yml" in candidates
    assert ".gitlab-ci.yml" in candidates
    assert "the local gate may differ from CI" in found["note"]
    assert found["source"] == ["cmake"]


def test_generated_cmake_makefile_is_skipped(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    _ = (project / "Makefile").write_text(
        '# CMAKE generated file: DO NOT EDIT!\n# Generated by "Unix Makefiles"\n\n'
        "lint:\n\t@true\ntest:\n\t@true\n",
        encoding="utf-8",
    )

    found = parsed(run_gate(str(project)).stdout)

    assert found["source"] == ["cmake"]
    assert not any(line.startswith("make ") for line in found["lint"] + found["test"])
    assert any("generated by CMake" in note for note in found["note"])


def test_bare_format_target_is_rejected(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    makefile = project / "Makefile"
    _ = makefile.write_text(
        "format:\n\t@true\nfmt:\n\t@true\nlint:\n\t@true\ntest:\n\t@true\n",
        encoding="utf-8",
    )

    bare = parsed(run_gate(str(project)).stdout)
    _ = makefile.write_text(
        "format-check:\n\t@true\nlint:\n\t@true\ntest:\n\t@true\n", encoding="utf-8"
    )
    checked = parsed(run_gate(str(project)).stdout)

    assert bare["source"] == ["makefile"]
    assert bare["lint"] == ["make lint"]
    assert "format" not in bare
    assert any("bare `format`" in note for note in bare["note"])
    assert checked["format"] == ["make format-check"]


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_named_file_missing_from_the_database_exits_two(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    assert configure(project).returncode == 0
    _ = (project / "src" / "extra.cpp").write_text(
        "int extra() { return 1; }\n", encoding="utf-8"
    )

    named = run_gate("--run", str(project), "src/greeter.cpp", "src/extra.cpp")
    sweep = run_gate("--run", str(project))

    assert named.returncode == 2, named.stdout + named.stderr
    assert "src/extra.cpp" in named.stderr
    assert sweep.returncode == 0, sweep.stdout + sweep.stderr
    assert "note: src/extra.cpp is not in" in sweep.stdout


_BUILD_FILE_NAMES: Final = ("CMakeLists.txt", "Makefile", "CMakePresets.json")
_QUOTED_GATE: Final = "clang-format --dry-run -Werror"


def test_fixture_build_files_never_set_werror() -> None:
    found = [
        f"{path.relative_to(FIXTURES_DIR)}:{number}"
        for path in sorted(FIXTURES_DIR.rglob("*"))
        if path.is_file()
        and (path.name in _BUILD_FILE_NAMES or path.suffix == ".cmake")
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        )
        if "-Werror" in line.replace(_QUOTED_GATE, "")
    ]

    assert found == []


# --- --full and malformed project content: exit 2 (could not run), never 1 -------------------

_FULL_TOOLS: Final = (
    "cmake",
    "ninja",
    "clang++",
    "clang-tidy",
    "run-clang-tidy",
    "ctest",
)


def _answering_fakes(bin_dir: Path, names: tuple[str, ...]) -> None:
    """Fakes that answer their probe and fail any real call, so nothing builds."""
    for name in names:
        shim = bin_dir / name
        _ = shim.write_text(
            '#!/bin/sh\ncase "$1" in --version|--help) exit 0 ;; esac\nexit 1\n',
            encoding="utf-8",
        )
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_full_exits_two_when_clang_format_is_a_failing_shim(tmp_path: Path) -> None:
    """A clang-format on PATH that fails `--version` cannot run: exit 2 with the reason."""
    project = copy_fixture("clean-cmake", tmp_path)
    bin_dir = tmp_path / "shims"
    bin_dir.mkdir()
    _answering_fakes(bin_dir, _FULL_TOOLS)
    shim = bin_dir / "clang-format"
    _ = shim.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    result = run_gate("--full", str(project), env=_shimmed_env(bin_dir))

    assert result.returncode == 2, result.stdout + result.stderr
    assert "clang-format --version exited 1" in result.stderr


def _unsplittable_database(project: Path) -> None:
    entry = {
        "directory": str(project),
        "file": "src/greeter.cpp",
        "command": 'clang++ -c "src/greeter.cpp',
    }
    _ = (project / "compile_commands.json").write_text(
        json.dumps([entry]), encoding="utf-8"
    )


def _unreadable_build_file(project: Path) -> None:
    (project / "loop.cmake").symlink_to(project / "src", target_is_directory=True)
    _ = subprocess.run(["git", "init"], cwd=project, check=True, capture_output=True)


def _unsplittable_gate_line(project: Path) -> None:
    _ = (project / "cpp-conventions.toml").write_text(
        '[gate]\nlint = \'echo "unterminated\'\ntest = "true"\n', encoding="utf-8"
    )


@pytest.mark.parametrize(
    ("mode", "breaker", "reason"),
    [
        ("print", _unsplittable_database, "compile_commands.json"),
        ("print", _unreadable_build_file, "loop.cmake"),
        ("--full", _unsplittable_gate_line, "lint"),
    ],
    ids=["database-command", "build-file", "full-gate-line"],
)
def test_malformed_project_content_exits_two_without_a_traceback(
    tmp_path: Path, mode: str, breaker: Callable[[Path], None], reason: str
) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    breaker(project)

    args = [str(project)] if mode == "print" else [mode, str(project)]
    result = run_gate(*args)

    assert result.returncode == 2, result.stdout + result.stderr
    assert "Traceback" not in result.stderr
    assert reason in result.stderr
