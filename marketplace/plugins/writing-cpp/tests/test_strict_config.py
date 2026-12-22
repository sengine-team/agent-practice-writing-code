"""The shipped strict files are valid, keep warnings-as-errors in the gate preset, and build."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import TYPE_CHECKING, Final, cast

from conftest import (
    EXAMPLE_CLANG_FORMAT,
    SHARED_TREE_UMASK,
    SKILL_DIR,
    STRICT_TIDY,
    copy_fixture,
    requires_tools,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

PRESETS: Final = SKILL_DIR / "strict-presets.json"
WARNINGS: Final = SKILL_DIR / "strict-warnings.cmake"
REQUIRED_PRESETS: Final = ("dev", "gate", "asan-ubsan", "asan-ubsan-o0", "tsan")
_BUILD_TIMEOUT: Final = 600.0
_WARNING_AS_ERROR: Final = "CMAKE_COMPILE_WARNING_AS_ERROR"
_FORBIDDEN: Final = ("-Werror", "CMAKE_CXX_CLANG_TIDY")
_SUBTRACTED: Final = re.compile(r"^\s+(-[a-z][A-Za-z0-9_.\-]+),?$", re.MULTILINE)

JsonObject = dict[str, object]


def _object(value: object) -> JsonObject:
    assert isinstance(value, dict)
    return {str(k): v for k, v in cast("dict[object, object]", value).items()}


def _objects(value: object) -> list[JsonObject]:
    assert isinstance(value, list)
    return [_object(item) for item in cast("list[object]", value)]


def _presets() -> JsonObject:
    return _object(json.loads(PRESETS.read_text("utf-8")))


def _configure_presets() -> dict[str, JsonObject]:
    return {
        str(entry["name"]): entry for entry in _objects(_presets()["configurePresets"])
    }


def _cache(preset: JsonObject) -> dict[str, str]:
    return {k: str(v) for k, v in _object(preset.get("cacheVariables", {})).items()}


def _flags(name: str) -> str:
    return _cache(_configure_presets()[name]).get("CMAKE_CXX_FLAGS", "")


def _run(
    cmd: Sequence[str],
    cwd: Path,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(cmd),
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        timeout=_BUILD_TIMEOUT,
        env=None if env is None else dict(env),
        umask=SHARED_TREE_UMASK,
    )


def _project(name: str, tmp_path: Path) -> Path:
    """A fixture copy that inherits the shipped presets."""
    project = copy_fixture(name, tmp_path)
    _ = shutil.copyfile(PRESETS, project / "CMakePresets.json")
    return project


def _configure(project: Path, preset: str) -> subprocess.CompletedProcess[str]:
    return _run(
        ["cmake", "--preset", preset, f"-DSTRICT_WARNINGS_CMAKE={WARNINGS}"], project
    )


@requires_tools("clang-tidy")
def test_every_named_check_exists() -> None:
    done = subprocess.run(
        ["clang-tidy", "--verify-config", f"--config-file={STRICT_TIDY}"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60.0,
    )

    assert done.returncode == 0, done.stdout + done.stderr
    assert "No config errors detected" in done.stdout + done.stderr


def test_every_subtracted_check_has_a_reason() -> None:
    text = STRICT_TIDY.read_text("utf-8")
    subtracted = [name for name in _SUBTRACTED.findall(text) if name != "-*"]

    assert len(subtracted) == 38
    for name in subtracted:
        assert re.search(rf"^#\s+{re.escape(name)}: \S", text, re.MULTILINE), name
    assert "WarningsAsErrors: '*'" in text
    assert "HeaderFilterRegex: '.*'" in text
    assert "ExcludeHeaderFilterRegex:" in text


def test_required_presets_exist() -> None:
    data = _presets()
    configure = set(_configure_presets())
    build = {str(entry["name"]) for entry in _objects(data["buildPresets"])}
    tests = _objects(data["testPresets"])

    assert set(REQUIRED_PRESETS) <= configure
    assert set(REQUIRED_PRESETS) <= build
    assert set(REQUIRED_PRESETS) <= {str(entry["name"]) for entry in tests}
    assert data["version"] == 6
    for entry in tests:
        if entry["name"] == "dev":
            assert _object(entry["execution"])["noTestsAction"] == "error"
        else:
            assert entry["inherits"] == "dev"
    gate = _configure_presets()["gate"]
    assert _cache(gate)["CMAKE_BUILD_TYPE"] == "RelWithDebInfo"
    assert _cache(gate)["CMAKE_CXX_COMPILER"] == "clang++"
    assert gate["inherits"] == "dev"


def test_only_gate_preset_sets_warning_as_error() -> None:
    setters = [
        name
        for name, preset in _configure_presets().items()
        if _WARNING_AS_ERROR in _cache(preset)
    ]

    assert setters == ["gate"]
    assert _cache(_configure_presets()["gate"])[_WARNING_AS_ERROR] == "ON"


def test_compiler_flag_files_contain_no_werror_or_cxx_clang_tidy() -> None:
    for path in (WARNINGS, PRESETS, STRICT_TIDY, EXAMPLE_CLANG_FORMAT):
        text = path.read_text("utf-8")
        for forbidden in _FORBIDDEN:
            assert forbidden not in text, f"{path.name} contains {forbidden}"
    for fixture in ("warn-project", "ubsan-overflow"):
        text = (
            SKILL_DIR.parent.parent / "tests" / "fixtures" / fixture / "CMakeLists.txt"
        ).read_text("utf-8")
        for forbidden in _FORBIDDEN:
            assert forbidden not in text, f"{fixture} contains {forbidden}"


def test_sanitizer_presets_are_non_recoverable_at_o1_and_o0() -> None:
    for name, level in (("asan-ubsan", "-O1"), ("asan-ubsan-o0", "-O0")):
        flags = _flags(name).split()
        assert level in flags, name
        assert "-fsanitize=address,undefined" in flags, name
        assert "-fno-sanitize-recover=undefined" in flags, name
        assert "-fno-omit-frame-pointer" in flags, name
        assert "-g" in flags, name
    assert "-fsanitize=thread" in _flags("tsan").split()


@requires_tools("cmake", "ninja", "clang++")
def test_gate_preset_builds_clean_fixture_and_fails_warn_project(
    tmp_path: Path,
) -> None:
    failing = _project("warn-project", tmp_path)
    assert _configure(failing, "gate").returncode == 0
    broken = _run(["cmake", "--build", "--preset", "gate"], failing)

    assert broken.returncode != 0
    assert "-Wunused-parameter" in broken.stdout + broken.stderr

    # The same project without the one violation builds under the same preset.
    clean_root = tmp_path / "clean"
    clean_root.mkdir()
    clean = _project("warn-project", clean_root)
    source = clean / "src" / "main.cpp"
    _ = source.write_text(
        source.read_text("utf-8").replace("int unused", "int"), encoding="utf-8"
    )
    assert _configure(clean, "gate").returncode == 0
    built = _run(["cmake", "--build", "--preset", "gate"], clean)
    assert built.returncode == 0, built.stdout + built.stderr
    tested = _run(["ctest", "--preset", "gate"], clean)
    assert tested.returncode == 0, tested.stdout + tested.stderr


@requires_tools("cmake", "ninja", "clang++")
def test_ubsan_overflow_exits_nonzero_with_a_code(tmp_path: Path) -> None:
    project = _project("ubsan-overflow", tmp_path)
    assert _configure(project, "asan-ubsan").returncode == 0
    built = _run(["cmake", "--build", "--preset", "asan-ubsan"], project)
    assert built.returncode == 0, built.stdout + built.stderr
    env = {**os.environ, "UBSAN_OPTIONS": "print_stacktrace=0"}

    # Not executed through ctest: a plain subprocess lets a signal show as a negative code.
    ran = _run([str(project / "build" / "asan-ubsan" / "overflow")], project, env)

    assert ran.returncode > 0, f"expected a normal nonzero exit, got {ran.returncode}"
    assert "signed integer overflow" in ran.stderr
