"""A justfile is a gate source: resolve_gate.sh and the Stop hook."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR, SKILL_DIR

if TYPE_CHECKING:
    from pathlib import Path

_GATE = SKILL_DIR / "resolve_gate.sh"
_COARSE = PLUGIN_DIR / "hooks" / "common" / "coarse_check.sh"
_LEDGER = PLUGIN_DIR / "hooks" / "common" / "rust_touch_ledger.py"
_MAKEFILE = "fmt:\n\t@true\nlint:\n\t@true\ntest:\n\t@true\n"
_JUSTFILE = "fmt:\n    @true\nlint:\n    @true\ntest:\n    @true\n"

# A stand-in for `just`: `--dump` prints $JUST_STUB_JSON; any other call is a recipe run.
_STUB = """#!/usr/bin/env bash
for argument in "$@"; do
  if [ "$argument" = "--dump" ]; then
    [ -z "${JUST_STUB_REJECT:-}" ] || { echo "error: $JUST_STUB_REJECT" >&2; exit 1; }
    cat "$JUST_STUB_JSON"
    exit 0
  fi
done
echo "just $*" >> "${JUST_STUB_LOG:-/dev/null}"
echo "${JUST_STUB_OUT:-}"
exit "${JUST_STUB_RC:-0}"
"""


def _recipe(
    *parameters: tuple[str, str, object], private: bool = False
) -> dict[str, object]:
    return {
        "private": private,
        "parameters": [
            {"name": name, "kind": kind, "default": default}
            for name, kind, default in parameters
        ],
    }


def _dump(tmp_path: Path, recipes: dict[str, dict[str, object]]) -> Path:
    path = tmp_path / "dump.json"
    path.write_text(json.dumps({"recipes": recipes}), encoding="utf-8")
    return path


def _bin_dir(tmp_path: Path, *, with_just: bool) -> Path:
    bin_dir = tmp_path / ("bin-just" if with_just else "bin-nojust")
    bin_dir.mkdir()
    for name in ("bash", "python3", "sed", "grep", "head", "dirname", "cat", "git"):
        found = shutil.which(name)
        assert found is not None, name
        (bin_dir / name).symlink_to(found)
    if with_just:
        stub = bin_dir / "just"
        stub.write_text(_STUB, encoding="utf-8")
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    return bin_dir


def _env(bin_dir: Path, **extra: str) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key != "PATH"}
    env["PATH"] = str(bin_dir)
    env.update(extra)
    return env


def _resolve(project: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [shutil.which("bash") or "bash", str(_GATE), str(project)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def _project(tmp_path: Path, **files: str) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    for name, text in files.items():
        (project / name).write_text(text, encoding="utf-8")
    return project


def _full() -> dict[str, dict[str, object]]:
    return {name: _recipe() for name in ("fmt", "lint", "test")}


def test_justfile_only_resolves_to_just_recipes(tmp_path: Path) -> None:
    project = _project(tmp_path, justfile=_JUSTFILE)
    dump = _dump(tmp_path, _full())

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "source: justfile",
        "fmt: just fmt",
        "lint: just lint",
        "test: just test",
    ]


def test_fmt_line_is_omitted_when_the_justfile_has_no_fmt_recipe(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path, justfile="lint:\n    @true\ntest:\n    @true\n")
    dump = _dump(tmp_path, {"lint": _recipe(), "test": _recipe()})

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert result.stdout.splitlines() == [
        "source: justfile",
        "lint: just lint",
        "test: just test",
    ]


def test_makefile_wins_when_both_files_exist(tmp_path: Path) -> None:
    project = _project(tmp_path, Makefile=_MAKEFILE, justfile=_JUSTFILE)
    dump = _dump(tmp_path, _full())

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert result.stdout.splitlines()[0] == "source: makefile"
    assert "just" not in result.stdout


def test_justfile_beats_the_lints_table_and_raw_cargo(tmp_path: Path) -> None:
    project = _project(
        tmp_path, justfile=_JUSTFILE, **{"Cargo.toml": "[lints.clippy]\nall = 'warn'\n"}
    )
    dump = _dump(tmp_path, _full())

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert result.stdout.splitlines()[0] == "source: justfile"


def test_justfile_without_just_is_reported_and_falls_back_to_cargo(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path, justfile=_JUSTFILE)

    result = _resolve(project, _env(_bin_dir(tmp_path, with_just=False)))

    assert result.returncode == 0, result.stderr
    assert "source: cargo" in result.stdout
    assert "just lint" not in result.stdout
    note = next(line for line in result.stdout.splitlines() if line.startswith("note:"))
    assert "`just` is not installed" in note
    assert "fmt, lint, test" in note


def test_irrelevant_justfile_without_just_adds_no_note(tmp_path: Path) -> None:
    project = _project(tmp_path, justfile="build:\n    @true\n")

    result = _resolve(project, _env(_bin_dir(tmp_path, with_just=False)))

    assert "justfile" not in result.stdout
    assert "no project gate found" in result.stdout


def test_rejected_justfile_falls_back_with_a_note(tmp_path: Path) -> None:
    project = _project(tmp_path, justfile="lint:\n  oops\n")
    dump = _dump(tmp_path, {})

    result = _resolve(
        project,
        _env(
            _bin_dir(tmp_path, with_just=True),
            JUST_STUB_JSON=str(dump),
            JUST_STUB_REJECT="Unknown start of token",
        ),
    )

    assert "source: cargo" in result.stdout
    note = next(line for line in result.stdout.splitlines() if line.startswith("note:"))
    assert "Unknown start of token" in note


def test_required_parameter_disqualifies_the_justfile(tmp_path: Path) -> None:
    project = _project(tmp_path, justfile=_JUSTFILE)
    dump = _dump(
        tmp_path,
        {
            "lint": _recipe(("path", "singular", "src")),
            "test": _recipe(("target", "singular", None)),
        },
    )

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert "source: cargo" in result.stdout


def test_defaulted_parameters_still_qualify(tmp_path: Path) -> None:
    project = _project(tmp_path, justfile=_JUSTFILE)
    dump = _dump(
        tmp_path,
        {
            "lint": _recipe(("path", "singular", "src")),
            "test": _recipe(("flags", "star", None)),
        },
    )

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert "source: justfile" in result.stdout


@pytest.mark.parametrize(
    ("just_present", "expect_output"), [(True, True), (False, False)]
)
def test_stop_hook_runs_just_lint_only_when_just_is_installed(
    tmp_path: Path, *, just_present: bool, expect_output: bool
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "justfile").write_text(_JUSTFILE, encoding="utf-8")
    git = ["git", "-c", "user.email=t@t", "-c", "user.name=t"]
    subprocess.run([*git, "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run([*git, "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        [*git, "commit", "-m", "i"], cwd=repo, check=True, capture_output=True
    )
    # The marker must stay untracked: the hook refuses a tracked one.
    marker = repo / ".claude" / "writing-rust-gate.local"
    marker.parent.mkdir()
    marker.write_text("")
    dump = _dump(tmp_path, _full())
    log = tmp_path / "just.log"
    bin_dir = _bin_dir(tmp_path, with_just=just_present)
    path = f"{bin_dir}:{os.environ['PATH']}" if just_present else str(bin_dir)

    env = {
        **os.environ,
        "PATH": path,
        "JUST_STUB_JSON": str(dump),
        "JUST_STUB_OUT": "LINT_ERROR_HERE",
        "JUST_STUB_RC": "1",
        "JUST_STUB_LOG": str(log),
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_RUST_HOOK_HOST": "claude",
        "WRITING_RUST_TOUCH_STATE_DIR": str(tmp_path / "touch-state"),
    }
    event = {"session_id": "s"}
    subprocess.run(
        ["python3", str(_LEDGER), "record", str(repo)],
        input=json.dumps(event),
        text=True,
        env=env,
        check=True,
    )
    result = subprocess.run(
        ["bash", str(_COARSE)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env=env,
        cwd=repo,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    if expect_output:
        assert "LINT_ERROR_HERE" in result.stdout
        assert "just lint" in result.stdout
        assert log.read_text(encoding="utf-8").strip() == "just lint"
    else:
        assert result.stdout == ""
