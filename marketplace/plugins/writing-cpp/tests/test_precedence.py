"""A project's own rules win over the shipped defaults, and the resolver says which governed.

Each test asserts the exact tidy command for each group of files, not only the config: line.
"""

from __future__ import annotations

import hashlib
import json
import re
import shlex
import shutil
from typing import TYPE_CHECKING, Final

import pytest
from conftest import (
    EXAMPLE_CLANG_FORMAT,
    STRICT_TIDY,
    config_fields,
    configure,
    copy_fixture,
    parsed,
    requires_cpp_toolchain,
    requires_tools,
    run_gate,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

_BUILD: Final = "build/gate"
_ROOT_FILES: Final = ("src/greeter.cpp", "src/main.cpp", "tests/test_greeter.cpp")
_ENGINE: Final = "src/engine/engine.cpp"
_FORCED: Final = "-warnings-as-errors='*'"
_CONFIG_NAMES: Final = (
    ".clang-tidy",
    ".clang-format",
    "CMakeLists.txt",
    "CMakePresets.json",
    "cpp-conventions.toml",
)


def _escape(text: str) -> str:
    return re.sub(r"[\\.^$*+?{}\[\]|()]", lambda match: "\\" + match.group(0), text)


def _files(project: Path, rels: Sequence[str]) -> str:
    """The quoted run-clang-tidy file regex: the named files under the project root, exactly."""
    root = _escape(project.resolve().as_posix())
    alternatives = "|".join(_escape(rel) for rel in sorted(rels))
    return shlex.quote(f"^{root}/({alternatives})$")


def _project_step(project: Path, rels: Sequence[str], build: str = _BUILD) -> str:
    return f"run-clang-tidy -p {build} -quiet {_files(project, rels)}"


def _shipped_step(project: Path, rels: Sequence[str]) -> str:
    config = shlex.quote(str(STRICT_TIDY))
    return f"run-clang-tidy -p {_BUILD} -quiet -config-file={config} {_FORCED} {_files(project, rels)}"


def _print(project: Path) -> dict[str, list[str]]:
    result = run_gate(str(project))
    assert result.returncode == 0, result.stderr
    return parsed(result.stdout)


def _tidy_steps(found: dict[str, list[str]]) -> list[str]:
    return [
        step
        for step in found["lint"][0].split(" && ")
        if step.startswith("run-clang-tidy")
    ]


def _notes(found: dict[str, list[str]]) -> str:
    return "\n".join(found.get("note", []))


def _digest(project: Path, *, everything: bool = False) -> dict[str, str]:
    found: dict[str, str] = {}
    for path in sorted(project.rglob("*")):
        rel = path.relative_to(project)
        if not path.is_file() or rel.parts[0] == "build":
            continue
        if everything or path.name in _CONFIG_NAMES or path.suffix == ".clang-tidy":
            found[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


# --- tidy configuration -------------------------------------------------------------------


def test_project_clang_tidy_wins_over_shipped(tmp_path: Path) -> None:
    project = copy_fixture("project-tidy", tmp_path)

    found = _print(project)

    assert _tidy_steps(found) == [_project_step(project, _ROOT_FILES)]
    fields = config_fields("config: " + found["config"][0])
    assert fields["tidy"] == ".clang-tidy"
    assert fields["format"] == ".clang-format"
    assert "strict-tidy.yaml" not in found["lint"][0]


def test_shipped_tidy_used_only_for_files_without_a_config(tmp_path: Path) -> None:
    bare = copy_fixture("cxx17-clean", tmp_path)
    governed = copy_fixture("clean-cmake", tmp_path)

    bare_found = _print(bare)
    governed_found = _print(governed)

    assert _tidy_steps(bare_found) == [_shipped_step(bare, _ROOT_FILES)]
    assert config_fields("config: " + bare_found["config"][0])["tidy"] == "shipped"
    assert _tidy_steps(governed_found) == [_project_step(governed, _ROOT_FILES)]
    assert "-config-file" not in governed_found["lint"][0]


def test_nested_configs_group_files_by_nearest(tmp_path: Path) -> None:
    project = copy_fixture("nested-tidy", tmp_path)

    found = _print(project)

    assert _tidy_steps(found) == [
        _project_step(project, _ROOT_FILES),
        _project_step(project, [_ENGINE]),
    ]
    fields = config_fields("config: " + found["config"][0])
    assert fields["tidy"] == ".clang-tidy,src/engine/.clang-tidy"


def test_partial_tree_mixes_project_and_shipped(tmp_path: Path) -> None:
    project = copy_fixture("partial-tidy", tmp_path)

    found = _print(project)

    assert _tidy_steps(found) == [
        _project_step(project, [_ENGINE]),
        _shipped_step(project, _ROOT_FILES),
    ]
    fields = config_fields("config: " + found["config"][0])
    assert fields["tidy"] == "src/engine/.clang-tidy,shipped"


def test_inherit_parent_config_lists_the_file_found(tmp_path: Path) -> None:
    project = copy_fixture("inherit-tidy", tmp_path)

    found = _print(project)

    assert _tidy_steps(found) == [
        _project_step(project, _ROOT_FILES),
        _project_step(project, [_ENGINE]),
    ]
    fields = config_fields("config: " + found["config"][0])
    assert fields["tidy"] == ".clang-tidy,src/engine/.clang-tidy"
    inherit = next(n for n in found["note"] if "InheritParentConfig" in n)
    assert "src/engine/.clang-tidy" in inherit
    assert "weak-gate" not in _notes(found)


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_project_config_without_warnings_as_errors_is_not_forced(
    tmp_path: Path,
) -> None:
    project = copy_fixture("no-warnings-tidy", tmp_path)
    found = _print(project)
    _ = shutil.copyfile(
        copy_fixture("fail-tidy", tmp_path) / "src" / "greeter.cpp",
        project / "src" / "greeter.cpp",
    )
    assert configure(project).returncode == 0

    run = run_gate("--run", str(project), "src/greeter.cpp")

    assert _tidy_steps(found) == [_project_step(project, _ROOT_FILES)]
    assert _FORCED not in found["lint"][0]
    assert "weak-gate: warnings are not errors in .clang-tidy" in _notes(found)
    assert run.returncode == 0, run.stdout + run.stderr
    count = re.search(r"weak-gate: (\d+) warnings? under \.clang-tidy", run.stdout)
    assert count is not None, run.stdout
    assert int(count.group(1)) >= 1


@pytest.mark.parametrize(
    ("fixture", "reason"),
    [
        ("weak-tidy", "weak-gate: .clang-tidy enables no checks"),
        ("no-warnings-tidy", "weak-gate: warnings are not errors in .clang-tidy"),
        ("core-group-off", "weak-gate: .clang-tidy disables the core group bugprone-*"),
        ("preset-own-flags", "weak-gate: preset gate sets -w"),
    ],
)
def test_weak_gate_note_for_each_trigger(
    tmp_path: Path, fixture: str, reason: str
) -> None:
    project = copy_fixture(fixture, tmp_path)

    found = _print(project)

    assert any(note.startswith(reason) for note in found["note"]), found["note"]
    if fixture == "weak-tidy":
        assert _tidy_steps(found) == []


# --- format, standard and exceptions --------------------------------------------------------


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_no_clang_format_skips_with_note_and_changes_nothing(tmp_path: Path) -> None:
    project = copy_fixture("no-clang-format", tmp_path)
    found = _print(project)
    assert configure(project).returncode == 0
    before = _digest(project, everything=True)

    run = run_gate("--run", str(project))

    assert "format" not in found
    assert config_fields("config: " + found["config"][0])["format"] == "none"
    assert any("no .clang-format" in note for note in found["note"])
    assert run.returncode == 0, run.stdout + run.stderr
    assert "no .clang-format" in run.stdout
    assert _digest(project, everything=True) == before


@requires_tools("cmake", "ninja", "clang++")
def test_declared_standard_comes_from_the_database(tmp_path: Path) -> None:
    project = copy_fixture("project-tidy", tmp_path)
    unset = config_fields("config: " + _print(project)["config"][0])
    assert configure(project).returncode == 0

    declared = config_fields("config: " + _print(project)["config"][0])

    assert unset["std"] == "unset"
    assert declared["std"] == "17"


def test_mixed_standards_print_std_mixed(tmp_path: Path) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    database = project / "compile_commands.json"

    def write(*flags: str) -> None:
        entries = [
            {
                "directory": str(project),
                "arguments": ["clang++", flag, "-c", f"src/f{index}.cpp"],
                "file": f"src/f{index}.cpp",
            }
            for index, flag in enumerate(flags)
        ]
        _ = database.write_text(json.dumps(entries), encoding="utf-8")

    write("-std=c++17", "-std=gnu++20")
    mixed = config_fields("config: " + _print(project)["config"][0])
    write("-std=c++2b", "-std=gnu++23")
    one = config_fields("config: " + _print(project)["config"][0])

    assert mixed["std"] == "mixed"
    assert one["std"] == "23"


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_cxx17_clean_file_passes_shipped_baseline(tmp_path: Path) -> None:
    project = copy_fixture("cxx17-clean", tmp_path)
    assert configure(project).returncode == 0

    run = run_gate("--run", str(project))
    fields = config_fields("config: " + _print(project)["config"][0])

    assert run.returncode == 0, run.stdout + run.stderr
    assert fields["tidy"] == "shipped"
    assert fields["std"] == "17"


def test_fno_exceptions_reports_forbidden(tmp_path: Path) -> None:
    forbidden = copy_fixture("fno-exceptions", tmp_path)
    plain = copy_fixture("clean-cmake", tmp_path)

    assert (
        config_fields("config: " + _print(forbidden)["config"][0])["exceptions"]
        == "forbidden"
    )
    assert (
        config_fields("config: " + _print(plain)["config"][0])["exceptions"]
        == "unknown"
    )


# --- the overrides table and shipped copies ---------------------------------------------------


def test_overrides_table_is_reported_and_applied(tmp_path: Path) -> None:
    project = copy_fixture("overrides", tmp_path)

    found = _print(project)

    fields = config_fields("config: " + found["config"][0])
    assert fields["overrides"] == "2"
    assert fields["exceptions"] == "forbidden"
    assert fields["tidy"] == ".clang-tidy,config/engine.clang-tidy"
    notes = found["note"]
    assert (
        "override: exceptions=forbidden scope=src/engine/** "
        "reason=the engine builds with -fno-exceptions"
    ) in notes
    assert (
        "override: tidy_config=config/engine.clang-tidy scope=src/engine/** "
        "reason=the engine keeps its own tidy profile"
    ) in notes
    assert _tidy_steps(found) == [
        _project_step(project, _ROOT_FILES),
        f"run-clang-tidy -p {_BUILD} -quiet -config-file=config/engine.clang-tidy "
        f"{_files(project, [_ENGINE])}",
    ]


@pytest.mark.parametrize(
    ("entry", "complaint"),
    [
        ('key = "naming"\nscope = "**"\nreason = "house style"\n', "naming"),
        ('key = "std"\nscope = "**"\n', "reason"),
    ],
)
def test_unknown_override_key_is_an_error(
    tmp_path: Path, entry: str, complaint: str
) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    _ = (project / "cpp-conventions.toml").write_text(
        f"[[overrides]]\n{entry}", encoding="utf-8"
    )

    result = run_gate(str(project))

    assert result.returncode == 2
    assert complaint in result.stderr
    assert "overrides" in result.stderr


@pytest.mark.parametrize(("mode", "status"), [(["--run"], 1), ([], 2)])
def test_undecodable_conventions_file_is_named_without_a_traceback(
    tmp_path: Path, mode: list[str], status: int
) -> None:
    project = copy_fixture("clean-cmake", tmp_path)
    _ = (project / "cpp-conventions.toml").write_bytes(b'style_guide = "\xff"\n')

    result = run_gate(*mode, str(project))

    assert result.returncode == status
    assert "cpp-conventions.toml" in result.stderr
    assert "can't decode byte 0xff" in result.stderr
    assert "Traceback" not in result.stderr


def test_byte_identical_shipped_copy_is_reported_shipped(tmp_path: Path) -> None:
    formatted = copy_fixture("shipped-copy", tmp_path)
    _ = shutil.copyfile(EXAMPLE_CLANG_FORMAT, formatted / ".clang-format")
    tidied = copy_fixture("clean-cmake", tmp_path)
    _ = shutil.copyfile(STRICT_TIDY, tidied / ".clang-tidy")

    format_found = _print(formatted)
    tidy_found = _print(tidied)

    assert config_fields("config: " + format_found["config"][0])["format"] == "shipped"
    assert config_fields("config: " + tidy_found["config"][0])["tidy"] == "shipped"
    assert any("byte-identical" in note for note in format_found["note"])
    assert any("byte-identical" in note for note in tidy_found["note"])


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_resolver_never_modifies_project_config(tmp_path: Path) -> None:
    project = copy_fixture("overrides", tmp_path)
    before = _digest(project)
    assert "cpp-conventions.toml" in before
    assert "config/engine.clang-tidy" in before

    _ = run_gate(str(project))
    assert configure(project).returncode == 0
    _ = run_gate("--run", str(project))
    _ = run_gate("--full", str(project))

    assert _digest(project) == before


@requires_cpp_toolchain
@requires_tools("run-clang-tidy")
def test_contradicting_project_rule_produces_a_note(tmp_path: Path) -> None:
    project = copy_fixture("contradicts-suppression", tmp_path)
    found = _print(project)
    assert configure(project).returncode == 0
    before = _digest(project, everything=True)

    run = run_gate("--run", str(project))

    bare = [note for note in found["note"] if "bare NOLINT" in note]
    assert len(bare) == 1
    assert "src/greeter.cpp:8" in bare[0]
    assert run.returncode == 0, run.stdout + run.stderr
    assert _digest(project, everything=True) == before
