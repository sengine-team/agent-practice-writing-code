"""The doc-example runner enforces each kind's claim and never lets a program abort."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Final

import cpp_doc_runner
import pytest
from conftest import FIXTURES_DIR, requires_tools
from cpp_doc_markers import DocExample, parse_document

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

NEGATIVE: Final = FIXTURES_DIR / "doc_negative"
needs_toolchain = requires_tools("clang++", "g++", "clang-tidy", "clang-format")


def _only(name: str) -> DocExample:
    (example,) = parse_document(NEGATIVE / name)
    return example


def _sanitizer_example() -> DocExample:
    return _only("bad_behavior_sanitizer_exit_zero.md")


@needs_toolchain
def test_good_block_failing_tidy_is_rejected(
    doc_scratch: Callable[[str], Path],
) -> None:
    result = cpp_doc_runner.run_block(
        _only("good_fails_tidy.md"), doc_scratch("good_fails_tidy")
    )
    assert not result.ok
    assert "tidy" in result.failed_layers
    assert "compiler" not in result.failed_layers


@needs_toolchain
def test_bad_gate_failing_a_different_layer_is_rejected(
    doc_scratch: Callable[[str], Path],
) -> None:
    result = cpp_doc_runner.run_block(
        _only("bad_gate_wrong_layer.md"), doc_scratch("bad_gate_wrong_layer")
    )
    assert not result.ok
    assert "tidy" in result.failed_layers
    assert "named layer compiler passed" in result.reason


@needs_toolchain
def test_bad_behavior_failing_the_gate_is_rejected(
    doc_scratch: Callable[[str], Path],
) -> None:
    result = cpp_doc_runner.run_block(
        _only("bad_behavior_fails_gate.md"), doc_scratch("bad_behavior_fails_gate")
    )
    assert not result.ok
    assert "compiler" in result.failed_layers


@needs_toolchain
def test_bad_behavior_sanitizer_run_exiting_zero_is_rejected(
    doc_scratch: Callable[[str], Path],
) -> None:
    result = cpp_doc_runner.run_block(
        _sanitizer_example(), doc_scratch("san_exit_zero")
    )
    assert not result.ok
    assert "sanitizer run exited 0" in result.reason


@needs_toolchain
def test_bad_behavior_sanitizer_block_without_main_is_rejected(
    doc_scratch: Callable[[str], Path],
) -> None:
    result = cpp_doc_runner.run_block(
        _only("bad_behavior_sanitizer_without_main.md"), doc_scratch("san_no_main")
    )
    assert not result.ok
    assert "main" in result.reason


def test_sanitizer_build_failure_is_rejected_not_read_as_a_failing_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def run(command: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        _ = cwd
        built = "-o" in command and str(command[-1]).endswith(
            cpp_doc_runner.SANITIZER_SUFFIX
        )
        return subprocess.CompletedProcess(
            list(command), 1 if built else 0, "", "link error"
        )

    monkeypatch.setattr(cpp_doc_runner, "run_command", run)
    result = cpp_doc_runner.run_block(_sanitizer_example(), tmp_path)
    assert not result.ok
    assert result.reason.startswith("sanitizer build failed")


@needs_toolchain
def test_bad_gate_tidy_with_a_compile_error_is_rejected(
    doc_scratch: Callable[[str], Path],
) -> None:
    result = cpp_doc_runner.run_block(
        _only("bad_gate_tidy_with_compile_error.md"), doc_scratch("tidy_compile_error")
    )
    assert not result.ok
    assert "compiler" in result.failed_layers
    assert "tidy" in result.reason


@needs_toolchain
def test_bad_gate_format_that_also_fails_tidy_is_rejected(
    doc_scratch: Callable[[str], Path],
) -> None:
    result = cpp_doc_runner.run_block(
        _only("bad_gate_format_with_tidy_error.md"), doc_scratch("format_and_tidy")
    )
    assert not result.ok
    assert "tidy" in result.failed_layers


def _stub_run(
    exit_code: int,
) -> Callable[[Sequence[str], Path], subprocess.CompletedProcess[str]]:
    """Every command succeeds except the sanitizer program, which ends with *exit_code*."""

    def run(command: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        _ = cwd
        code = (
            exit_code
            if str(command[0]).endswith(cpp_doc_runner.SANITIZER_SUFFIX)
            else 0
        )
        return subprocess.CompletedProcess(list(command), code, "", "")

    return run


@pytest.mark.parametrize("signal_exit", [-6, -11])
def test_signal_exit_is_rejected(
    signal_exit: int, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(cpp_doc_runner, "run_command", _stub_run(signal_exit))
    with pytest.raises(cpp_doc_runner.HarnessError, match="signal"):
        _ = cpp_doc_runner.run_block(_sanitizer_example(), tmp_path)


def test_positive_sanitizer_exit_is_accepted_with_stubs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(cpp_doc_runner, "run_command", _stub_run(1))
    assert cpp_doc_runner.run_block(_sanitizer_example(), tmp_path).ok


def test_only_good_main_and_sanitizer_blocks_may_execute(tmp_path: Path) -> None:
    def example(kind: str, body: str, sanitizer: str | None = None) -> DocExample:
        return DocExample("d.md", 0, kind, 20, body, "", "s", None, sanitizer)

    main = "int main() { return 0; }"
    assert cpp_doc_runner.may_execute(example("good", main))
    assert cpp_doc_runner.may_execute(
        example("good", "auto main() -> int { return 0; }")
    )
    assert not cpp_doc_runner.may_execute(example("good", "int main_helper();"))
    assert not cpp_doc_runner.may_execute(example("bad-behavior", main))
    assert not cpp_doc_runner.may_execute(example("bad-gate", main))
    assert not cpp_doc_runner.may_execute(example("illustrative", main))
    assert cpp_doc_runner.may_execute(example("bad-behavior", main, "ubsan"))


def test_compile_commands_hold_one_entry_per_block(tmp_path: Path) -> None:
    first = DocExample("d.md", 0, "illustrative", 17, "int a;", "", "one", None, None)
    second = DocExample("d.md", 1, "illustrative", 23, "int b;", "", "two", None, None)
    for example in (first, second, first):
        cpp_doc_runner.write_compile_commands(example, tmp_path)
    entries = json.loads(
        (tmp_path / "compile_commands.json").read_text(encoding="utf-8")
    )
    assert [entry["file"] for entry in entries] == ["two.cpp", "one.cpp"]
    assert "-std=c++23" in entries[0]["arguments"]
    assert (tmp_path / ".clang-tidy").is_file()
    assert (tmp_path / ".clang-format").is_file()


def test_child_environment_has_no_abort_on_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ASAN_OPTIONS", "abort" + "_on_" + "error=1")
    environment = cpp_doc_runner.child_environment()
    needle = "abort" + "_on_" + "error"
    assert all(needle not in f"{key}={value}" for key, value in environment.items())
    assert environment["ASAN_OPTIONS"] != ""


def test_runner_sets_rlimit_core_zero() -> None:
    done = cpp_doc_runner.run_command(
        [
            sys.executable,
            "-I",
            "-c",
            "import resource; print(resource.getrlimit(resource.RLIMIT_CORE))",
        ],
        cwd=Path.cwd(),
    )
    assert done.stdout.strip() == "(0, 0)"


def test_runner_source_never_names_abort_on_error() -> None:
    source = Path(cpp_doc_runner.__file__).read_text(encoding="utf-8")
    needle = "abort" + "_on_" + "error"
    assert needle not in source


@needs_toolchain
@pytest.mark.parametrize(
    ("body", "accepted"),
    [
        ("Widget make(Config config) { return Widget{config}; }", True),
        ("int value = ;", False),
        ("int broken( {", False),
        ('#include "no_such_header_anywhere.hpp"', False),
    ],
)
def test_illustrative_allows_semantic_errors_only(
    body: str, accepted: bool, doc_scratch: Callable[[str], Path]
) -> None:
    example = DocExample("i.md", 0, "illustrative", 20, body, "", "snippet", None, None)
    assert cpp_doc_runner.run_block(example, doc_scratch("illustrative")).ok is accepted


@needs_toolchain
def test_illustrative_missing_third_party_header_is_a_skip_naming_it(
    doc_scratch: Callable[[str], Path],
) -> None:
    result = cpp_doc_runner.run_block(
        _only("illustrative_third_party_header.md"), doc_scratch("third_party_header")
    )
    assert result.ok
    assert "nosuchlib/api.h" in result.skip_reason


@needs_toolchain
def test_illustrative_missing_standard_header_still_fails(
    doc_scratch: Callable[[str], Path],
) -> None:
    result = cpp_doc_runner.run_block(
        _only("illustrative_std_header_missing.md"), doc_scratch("std_header_missing")
    )
    assert not result.ok
    assert result.skip_reason == ""


@needs_toolchain
def test_illustrative_syntax_error_beside_a_missing_header_is_hidden_by_the_skip(
    doc_scratch: Callable[[str], Path],
) -> None:
    result = cpp_doc_runner.run_block(
        _only("illustrative_header_and_syntax_error.md"),
        doc_scratch("header_and_syntax_error"),
    )
    # clang stops at the missing header, so the later error is not seen: documented.
    assert result.ok
    assert "nosuchlib/api.h" in result.skip_reason
