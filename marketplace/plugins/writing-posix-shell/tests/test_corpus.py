"""Faulty/corrected runtime pairs under two independent real POSIX shells."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR
from test_resolve_gate import TOOLS

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

CORPUS = PLUGIN_DIR / "tests/fixtures/corpus"
TARGETS = (("dash",), ("busybox", "ash"))


@dataclass(frozen=True)
class Expected:
    code: int
    out: str = ""
    error: str = ""
    files: tuple[str, ...] = ()


@dataclass(frozen=True)
class Case:
    name: str
    faulty: Expected
    corrected: Expected
    arguments: tuple[str, ...] = ()


CASES = (
    Case("conditional", Expected(0, "published\n", files=("published",)), Expected(47)),
    Case("substitution", Expected(0, "partial\n", files=("published",)), Expected(31)),
    Case(
        "assignment-status",
        Expected(0, "published\n", files=("published",)),
        Expected(32),
    ),
    Case("producer", Expected(0, "partial\n", files=("published",)), Expected(33)),
    Case(
        "pipeline-stage", Expected(0, "published\n", files=("published",)), Expected(34)
    ),
    Case(
        "sigpipe", Expected(0, "first\n", files=("published",)), Expected(0, "first\n")
    ),
    Case(
        "unset-input",
        Expected(2, error="parameter"),
        Expected(64, error="input required"),
    ),
    Case(
        "empty-input",
        Expected(0, files=("published",)),
        Expected(64, error="input required"),
        ("",),
    ),
    Case("unmatched-glob", Expected(0, "./*.txt\n"), Expected(0)),
    Case(
        "filenames",
        Expected(0, "<two>\n<words>\n<line>\n<break>\n<literal*>\n<literalX>\n"),
        Expected(0, "<two words>\n<line\nbreak>\n<literal*>\n"),
    ),
    Case(
        "option-argument",
        Expected(1, error="option", files=("published",)),
        Expected(0, "payload\n", files=("published",)),
        ("-source",),
    ),
    Case(
        "failed-cd",
        Expected(0, error="cd:", files=("published",)),
        Expected(37, error="cd:"),
    ),
    Case(
        "signal-cleanup",
        Expected(-15, "ready\n", files=("scratch",)),
        Expected(143, "ready\n"),
    ),
    Case(
        "signal-cleanup",
        Expected(-2, "ready\n", files=("scratch",)),
        Expected(130, "ready\n"),
        ("INT",),
    ),
    Case("cleanup-status", Expected(0), Expected(29)),
    Case(
        "cleanup-failure",
        Expected(61, files=("scratch",)),
        Expected(29, error="cleanup failed", files=("scratch",)),
    ),
    Case(
        "publication",
        Expected(0, files=("published",)),
        Expected(0, files=("published",)),
    ),
    Case(
        "utility-portability",
        Expected(1, error="modeled BSD sed", files=("published",)),
        Expected(0, "new\n", files=("published",)),
    ),
    Case("bash-boundary", Expected(2, error="("), Expected(0, "one\ntwo words\n")),
    Case("expected-status", Expected(1), Expected(0, "no match\n")),
    Case(
        "argument-list",
        Expected(0, "<two>\n<words>\n<star*>\n"),
        Expected(0, "<two words>\n<star*>\n"),
        ("two words", "star*"),
    ),
    Case(
        "command-construction",
        Expected(0, files=("INJECTED", "published")),
        Expected(0, "$(touch INJECTED)\n", files=("published",)),
        ("$(touch INJECTED)",),
    ),
    Case("sourced-options", Expected(96), Expected(0, "preserved\n")),
    Case(
        "enumeration",
        Expected(0, "<two>\n<words>\n<line>\n<break>\n"),
        Expected(0, "<line\nbreak>\n<two words>\n"),
    ),
)


def controlled_environment(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    return {
        "PATH": f"{TOOLS}:{os.environ['PATH']}:/usr/bin:/bin",
        "HOME": "/nonexistent",
        "LC_ALL": "C",
        "TZ": "UTC",
        **(extra or {}),
    }


def run_child(
    script: Path,
    cwd: Path,
    target: tuple[str, ...],
    *arguments: str,
    extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    assert shutil.which(target[0], path=controlled_environment()["PATH"]), (
        f"INCOMPLETE: missing {target}"
    )
    return subprocess.run(
        [*target, str(script), *arguments],
        cwd=cwd,
        env=controlled_environment(extra),
        text=True,
        capture_output=True,
        check=False,
        timeout=10,
    )


@pytest.mark.parametrize("target", TARGETS, ids=("dash", "busybox-ash"))
@pytest.mark.parametrize("variant", ["faulty", "corrected"])
@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_runtime_pairs(
    tmp_path: Path, target: tuple[str, ...], variant: str, case: Case
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    (work / ".nobackup").touch()
    extra: dict[str, str] = {}
    initial: dict[str, str] = {}
    if case.name == "filenames":
        initial = dict.fromkeys(
            ("two words", "line\nbreak", "literal*", "literalX"), "payload\n"
        )
    if case.name == "enumeration":
        initial = dict.fromkeys(("two words", "line\nbreak"), "payload\n")
        adapter = tmp_path / "selected interpreter"
        adapter.write_text("#!/bin/sh\nexec " + shlex.join(target) + ' "$@"\n')
        adapter.chmod(0o755)
        extra["TEST_INTERPRETER"] = str(adapter)
    if case.name == "option-argument":
        initial = {"-source": "payload\n"}
    for name, content in initial.items():
        (work / name).write_text(content)
    if case.name in {"utility-portability", "cleanup-failure"}:
        tools = (
            "modeled-bsd-tools"
            if case.name == "utility-portability"
            else "failing-tools"
        )
        key, executable = (
            ("TEST_SED", "sed")
            if case.name == "utility-portability"
            else ("TEST_RM", "rm")
        )
        extra[key] = str(CORPUS / tools / executable)
    result = run_child(
        CORPUS / case.name / f"{variant}.sh", work, target, *case.arguments, extra=extra
    )
    expected = case.faulty if variant == "faulty" else case.corrected
    assert result.returncode == expected.code, result.stderr
    if case.name == "enumeration" and variant == "corrected":
        assert sorted(re.findall(r"<(.*?)>\n", result.stdout, re.DOTALL)) == sorted(
            initial
        )
    else:
        assert result.stdout == expected.out
    if expected.error:
        folded = result.stderr.casefold()
        loose = case.name == "option-argument" and ("option" in folded or "unexpected argument" in folded)
        assert expected.error in result.stderr or loose, result.stderr  # uutils or GNU cat
    else:
        assert result.stderr == ""
    effects = tuple(
        sorted(
            path.name
            for path in work.iterdir()
            if path.name not in {".nobackup", *initial}
        )
    )
    assert effects == expected.files
    for name, content in initial.items():
        assert (work / name).read_text() == content
    if case.name == "publication":
        assert (work / "published").read_text() == "payload\n"
        assert (work / "published").stat().st_mode & 0o777 == (
            0o600 if variant == "faulty" else 0o644
        )
    if (
        case.name in {"option-argument", "command-construction", "utility-portability"}
        and variant == "corrected"
    ):
        assert (work / "published").read_text() == expected.out


@pytest.mark.parametrize("target", TARGETS, ids=("dash", "busybox-ash"))
@pytest.mark.parametrize("enabled", [False, True])
def test_library_preserves_enabled_and_disabled_options(
    tmp_path: Path, target: tuple[str, ...], enabled: bool
) -> None:
    command = (
        "set -eu; " if enabled else "set +eu; "
    ) + 'before=$-; . "$1"; [ "$before" = "$-" ]'
    result = subprocess.run(
        [
            *target,
            "-c",
            command,
            "library-test",
            str(CORPUS / "sourced-options/library-good.sh"),
        ],
        cwd=tmp_path,
        env=controlled_environment(),
        text=True,
        capture_output=True,
        check=False,
        timeout=10,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


@pytest.mark.parametrize("target", [("bash",), ("bash", "--posix")])
def test_bash_accepts_the_fixture_rejected_by_both_targets(
    tmp_path: Path, target: tuple[str, ...]
) -> None:
    result = run_child(CORPUS / "bash-boundary/faulty.sh", tmp_path, target)
    assert (result.returncode, result.stdout, result.stderr) == (
        0,
        "one\ntwo words\n",
        "",
    )


@pytest.mark.parametrize("target", TARGETS, ids=("dash", "busybox-ash"))
def test_sigpipe_is_observed_from_the_producer(
    tmp_path: Path, target: tuple[str, ...]
) -> None:
    result = subprocess.run(
        [
            *target,
            "-c",
            'mkfifo ./stream; yes > ./stream & producer=$!; head -n 1 < ./stream > /dev/null; if wait "$producer"; then exit 99; else status=$?; fi; rm ./stream; [ "$status" -gt 128 ]; printf "%s\\n" "$status"',
        ],
        cwd=tmp_path,
        env=controlled_environment(),
        text=True,
        capture_output=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert int(result.stdout) > 128
    assert not (tmp_path / "stream").exists()


def test_test_environment_is_isolated() -> None:
    assert "BASH_ENV" not in controlled_environment()
    assert controlled_environment()["PATH"].split(os.pathsep)[0] == str(TOOLS)


@pytest.mark.parametrize("target", TARGETS, ids=("dash", "busybox-ash"))
@pytest.mark.parametrize(
    "name", ["two words", "tab\tname", "line\nbreak", "-source", "quote'and*glob"]
)
def test_actual_unusual_path_arguments(
    tmp_path: Path, target: tuple[str, ...], name: str
) -> None:
    source = tmp_path / name
    source.write_text("payload\n")
    result = run_child(CORPUS / "option-argument/corrected.sh", tmp_path, target, name)
    assert (result.returncode, result.stdout, result.stderr) == (0, "payload\n", "")
    assert (tmp_path / "published").read_text() == source.read_text() == "payload\n"
