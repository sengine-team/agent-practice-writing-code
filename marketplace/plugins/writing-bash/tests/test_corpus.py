"""Real child-shell regressions; faulty cases prove each hazard is reachable."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR
from test_resolve_gate import TOOLS, invoke, project

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

CORPUS = PLUGIN_DIR / "tests/fixtures/corpus"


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
        "local-status", Expected(0, "published\n", files=("published",)), Expected(32)
    ),
    Case("producer", Expected(0, "partial\n", files=("published",)), Expected(33)),
    Case("sigpipe", Expected(141, "1\n"), Expected(0, "1\n", files=("published",))),
    Case(
        "unset-input",
        Expected(1, error="unbound variable"),
        Expected(64, error="input required"),
    ),
    Case(
        "empty-input",
        Expected(0, files=("published",)),
        Expected(64, error="input required"),
        ("",),
    ),
    Case("unmatched-glob", Expected(0, "*.txt\n"), Expected(0)),
    Case(
        "filenames",
        Expected(0, "<two>\n<words>\n<line>\n<break>\n<literal*>\n<literalX>\n"),
        Expected(0, "<two words>\n<line\nbreak>\n<literal*>\n"),
    ),
    Case(
        "option-argument",
        Expected(1, error="invalid option"),
        Expected(0, "payload\n", files=("published",)),
        ("-source",),
    ),
    Case(
        "failed-cd",
        Expected(0, files=("published",), error="No such file"),
        Expected(37, error="No such file"),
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
        Expected(1, error="BSD sed: -i requires suffix", files=("published",)),
        Expected(0, "new\n", files=("published",)),
    ),
    Case(
        "posix-boundary",
        Expected(2, error="Syntax error"),
        Expected(0, "one\ntwo words\n"),
    ),
    Case("arithmetic", Expected(1), Expected(0, "1\n")),
    Case("expected-status", Expected(1), Expected(0, "no match\n")),
    Case(
        "argument-array",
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
)


def controlled_environment(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    return {
        "PATH": f"{TOOLS}:/usr/bin:/bin",
        "HOME": "/nonexistent",
        "LC_ALL": "C",
        "TZ": "UTC",
        **(extra or {}),
    }


def run_child(
    script: Path,
    cwd: Path,
    *arguments: str,
    interpreter: str = "/bin/bash",
    extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [interpreter, "--noprofile", "--norc", str(script), *arguments],
        cwd=cwd,
        env=controlled_environment(extra),
        text=True,
        capture_output=True,
        check=False,
        timeout=10,
    )


TOOL_FOLDERS = {"utility-portability": "bsd-tools", "cleanup-failure": "failing-tools"}
PUBLISHES_ITS_OUTPUT = {"option-argument", "command-construction", "utility-portability"}


def prepare(case: Case, work: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Fill *work* for the case; return its extra environment and its starting files."""
    extra: dict[str, str] = {}
    initial: dict[str, str] = {}
    if case.name == "filenames":
        initial = dict.fromkeys(
            ("two words", "line\nbreak", "literal*", "literalX"), "payload\n"
        )
    elif case.name == "option-argument":
        initial = {"-source": "payload\n"}
    elif case.name in TOOL_FOLDERS:
        tools = CORPUS / TOOL_FOLDERS[case.name]
        extra["PATH"] = f"{tools}:{controlled_environment()['PATH']}"
    for name, value in initial.items():
        (work / name).write_text(value)
    return extra, initial


def check_published(case: Case, variant: str, out: str, published: Path) -> None:
    """Check the published file, for the cases where its content or mode is the point."""
    if case.name == "utility-portability" and variant == "faulty":
        assert published.read_text() == "old\n"
    if case.name == "publication":
        assert published.read_text() == "payload\n"
        mode = 0o600 if variant == "faulty" else 0o644
        assert published.stat().st_mode & 0o777 == mode
    if case.name in PUBLISHES_ITS_OUTPUT and variant == "corrected":
        assert published.read_text() == out


@pytest.mark.parametrize("variant", ["faulty", "corrected"])
@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_child_corpus(tmp_path: Path, case: Case, variant: str) -> None:
    work = tmp_path / "work"
    work.mkdir()
    (work / ".nobackup").touch()
    extra, initial = prepare(case, work)
    result = run_child(
        CORPUS / case.name / f"{variant}.bash", work, *case.arguments, extra=extra
    )
    expected = case.faulty if variant == "faulty" else case.corrected
    assert result.returncode == expected.code, result.stderr
    assert result.stdout == expected.out
    if expected.error:
        assert expected.error in result.stderr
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
    for name, value in initial.items():
        assert (work / name).read_text() == value
    check_published(case, variant, expected.out, work / "published")


def old_bash() -> Path:
    interpreter = TOOLS / "bash44"
    if not interpreter.is_file():
        pytest.fail(
            f"INCOMPLETE: exact compatibility interpreter missing: {interpreter}"
        )
    result = subprocess.run(
        [str(interpreter), "--version"], text=True, capture_output=True, check=True
    )
    assert "version 4.4.18" in result.stdout, result.stdout
    return interpreter


def test_actual_older_bash_behavior(tmp_path: Path) -> None:
    interpreter = str(old_bash())
    bad = run_child(
        CORPUS / "older-version/faulty.bash", tmp_path, interpreter=interpreter
    )
    assert bad.returncode == 1
    assert "bad substitution" in bad.stderr
    assert bad.stdout == ""
    good = run_child(
        CORPUS / "older-version/corrected.bash", tmp_path, interpreter=interpreter
    )
    assert (good.returncode, good.stdout, good.stderr) == (0, "OK\n", "")


@pytest.mark.parametrize("version", ["current", "4.4.18"])
@pytest.mark.parametrize("options", ["enabled", "disabled"])
def test_library_preserves_both_caller_states(version: str, options: str) -> None:
    interpreter = "/bin/bash" if version == "current" else str(old_bash())
    setting = (
        "set -euo pipefail" if options == "enabled" else "set +eu; set +o pipefail"
    )
    comparison = (
        "[[ -o errexit && -o nounset && -o pipefail ]]"
        if options == "enabled"
        else "[[ ! -o errexit && ! -o nounset && ! -o pipefail ]]"
    )
    command = setting + '; source "$1"; ' + comparison
    result = subprocess.run(
        [
            interpreter,
            "--noprofile",
            "--norc",
            "-c",
            command,
            "library-test",
            str(CORPUS / "sourced-options/library-good.bash"),
        ],
        env=controlled_environment(),
        text=True,
        capture_output=True,
        check=False,
        timeout=10,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_resolver_selects_actual_older_bash_from_path(tmp_path: Path) -> None:
    root = project(tmp_path)
    binary = tmp_path / "bin"
    binary.mkdir()
    (binary / ".nobackup").touch()
    (binary / "bash").symlink_to(old_bash())
    for name in ("python3", "git", "shellcheck", "shfmt"):
        target = shutil.which(name, path=f"{TOOLS}:{os.environ['PATH']}")
        assert target, f"INCOMPLETE: missing required {name}"
        (binary / name).symlink_to(target)
    shutil.copyfile(CORPUS / "older-version/corrected.bash", root / "ok.bash")
    env = controlled_environment({"PATH": str(binary)})
    too_old = invoke(root, "--run", "ok.bash", env=env)
    assert too_old.returncode == 2
    assert "selected Bash 4.4.18" in too_old.stdout
    assert "below the required minimum" in too_old.stdout
    shutil.copyfile(
        CORPUS / "older-version/shell-conventions.toml", root / "shell-conventions.toml"
    )
    accepted = invoke(root, "--run", "ok.bash", env=env)
    assert accepted.returncode == 0, accepted.stdout + accepted.stderr
    assert "required minimum 4.4.18" in accepted.stdout


_STATIC_CATCH_CASES = (
    "argument-array", "arithmetic", "cleanup-failure", "cleanup-status",
    "command-construction", "conditional", "failed-cd", "filenames",
    "local-status", "older-version", "option-argument", "posix-boundary",
    "producer", "publication", "sigpipe", "substitution",
    "unmatched-glob", "utility-portability",
)


@pytest.mark.parametrize("name", _STATIC_CATCH_CASES)
def test_gate_catches_faulty_and_accepts_corrected_corpus(tmp_path: Path, name: str) -> None:
    root = project(tmp_path)
    case_dir = CORPUS / name
    if (case_dir / "shell-conventions.toml").exists():
        shutil.copyfile(case_dir / "shell-conventions.toml", root / "shell-conventions.toml")
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    shutil.copyfile(case_dir / "faulty.bash", root / "case.bash")
    bad = invoke(root, "--run", "case.bash", env=env)
    assert bad.returncode == 1, bad.stdout + bad.stderr
    assert "ast:" in bad.stdout or "lint: 'case.bash': status 1" in bad.stdout, bad.stdout
    shutil.copyfile(case_dir / "corrected.bash", root / "case.bash")
    good = invoke(root, "--run", "case.bash", env=env)
    assert good.returncode == 0, good.stdout + good.stderr


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ('#!/usr/bin/env bash\nset -euo pipefail\ntmp=x\ntrap "rm -f $tmp" EXIT\n', 1),
        ('#!/usr/bin/env bash\nset -euo pipefail\nwhich bash >/dev/null\n', 1),
        ('#!/usr/bin/env bash\nset -euo pipefail\ni=0\nif ((i++)); then :; fi\n', 0),
        ('#!/usr/bin/env bash\nset -euo pipefail\nfor f in *.txt; do\n\t[[ -e $f ]] || continue\n\tprintf "%s\\n" "$f"\ndone\n', 0),
        ('#!/usr/bin/env bash\nset -euo pipefail\nshopt -s inherit_errexit\nv=$(\n\tfalse\n\tprintf x\n)\nprintf "%s\\n" "$v"\n', 0),
    ],
)
def test_ast_and_optional_shellcheck_edge_cases(tmp_path: Path, body: str, expected: int) -> None:
    root = project(tmp_path)
    (root / "case.bash").write_text(body)
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", "case.bash", env=env)
    assert result.returncode == expected, result.stdout + result.stderr
