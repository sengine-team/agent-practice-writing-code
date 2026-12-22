"""A justfile is a gate source: resolve_gate.sh, justfile_recipes.py and the Stop hook."""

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
_HELPER = SKILL_DIR / "justfile_recipes.py"
_HOOKS = PLUGIN_DIR / "hooks" / "common"
_COARSE = _HOOKS / "coarse_typecheck.sh"
_CODEX = _HOOKS / "codex_coarse_typecheck.sh"
_GROK = _HOOKS / "grok_coarse_typecheck.sh"
_LEDGER = _HOOKS / "python_touch_ledger.py"

_FULL = "lint:\n\t@true\ntypecheck:\n\t@true\ntest:\n\t@true\n"
_FULL_JUST = "lint:\n    @true\ntypecheck:\n    @true\ntest:\n    @true\n"

# A stand-in for `just`: `--dump` prints the JSON in $JUST_STUB_JSON, `--justfile` is
# accepted and ignored, and any other call is a recipe run that prints $JUST_STUB_OUT
# and exits $JUST_STUB_RC.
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


def _hook_repo(tmp_path: Path, justfile: str) -> Path:
    """A git repo holding a justfile, with the Stop-hook opt-in marker set."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "justfile").write_text(justfile, encoding="utf-8")
    git = ["git", "-c", "user.email=t@t", "-c", "user.name=t"]
    subprocess.run([*git, "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run([*git, "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        [*git, "commit", "-m", "i"], cwd=repo, check=True, capture_output=True
    )
    # The marker must stay untracked: the hook refuses a tracked one.
    marker = repo / ".claude" / "writing-python-gate.local"
    marker.parent.mkdir()
    marker.write_text("")
    return repo


def _run_stop(
    repo: Path, script: Path, env_extra: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    """Record one Python touch, then run a Stop-hook script for it."""
    host = "codex" if script == _CODEX else "grok" if script == _GROK else "claude"
    event = {"sessionId": "s"} if host == "grok" else {"session_id": "s"}
    env = {
        **os.environ,
        **env_extra,
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
        "WRITING_PYTHON_HOOK_HOST": host,
        "WRITING_PYTHON_TOUCH_STATE_DIR": str(repo.parent / "touch-state"),
    }
    subprocess.run(
        ["python3", str(_LEDGER), "record", str(repo)],
        input=json.dumps(event),
        text=True,
        env=env,
        check=True,
    )
    return subprocess.run(
        ["bash", str(script)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env=env,
        cwd=repo,
        check=False,
    )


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
    """A PATH holding only what the resolver needs, with or without a stub `just`."""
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


def _full_recipes() -> dict[str, dict[str, object]]:
    return {name: _recipe() for name in ("lint", "typecheck", "test")}


def test_justfile_only_resolves_to_just_recipes(tmp_path: Path) -> None:
    project = _project(tmp_path, justfile=_FULL_JUST)
    dump = _dump(tmp_path, {**_full_recipes(), "format": _recipe()})

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[1] == "lint:      just lint"
    assert "format:    just format" in lines
    assert "typecheck: just typecheck" in lines
    assert any(line.startswith("test:      just test") for line in lines)
    assert "note:" not in result.stdout


@pytest.mark.parametrize("name", ["justfile", "Justfile", ".justfile"])
def test_every_justfile_spelling_is_found(tmp_path: Path, name: str) -> None:
    project = _project(tmp_path)
    (project / name).write_text(_FULL_JUST, encoding="utf-8")
    dump = _dump(tmp_path, _full_recipes())

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert "typecheck: just typecheck" in result.stdout


def test_makefile_wins_when_both_files_define_the_triplet(tmp_path: Path) -> None:
    project = _project(tmp_path, Makefile=_FULL, justfile=_FULL_JUST)
    dump = _dump(tmp_path, _full_recipes())

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert "typecheck: make typecheck" in result.stdout
    assert "just" not in result.stdout


def test_justfile_triplet_beats_a_lone_makefile_gate(tmp_path: Path) -> None:
    project = _project(tmp_path, Makefile="gate:\n\t@true\n", justfile=_FULL_JUST)
    dump = _dump(tmp_path, _full_recipes())

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert "typecheck: just typecheck" in result.stdout


def test_partial_makefile_does_not_hide_a_justfile(tmp_path: Path) -> None:
    project = _project(tmp_path, Makefile="test:\n\t@true\n", justfile=_FULL_JUST)
    dump = _dump(tmp_path, _full_recipes())

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert "typecheck: just typecheck" in result.stdout


@pytest.mark.parametrize(
    ("recipe", "expected"), [("gate", "just gate"), ("check", "just check")]
)
def test_single_recipe_gate(tmp_path: Path, recipe: str, expected: str) -> None:
    project = _project(tmp_path, justfile=f"{recipe}:\n    @true\n")
    dump = _dump(tmp_path, {recipe: _recipe()})

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert result.stdout.splitlines()[1] == f"typecheck: {expected}"


def test_gate_recipe_is_preferred_over_check(tmp_path: Path) -> None:
    project = _project(tmp_path, justfile="gate:\n    @true\ncheck:\n    @true\n")
    dump = _dump(tmp_path, {"gate": _recipe(), "check": _recipe()})

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert result.stdout.splitlines()[1] == "typecheck: just gate"


def test_justfile_without_just_is_reported_and_falls_back(tmp_path: Path) -> None:
    project = _project(
        tmp_path, justfile=_FULL_JUST, **{"pyproject.toml": "[tool.ruff]\n"}
    )

    result = _resolve(project, _env(_bin_dir(tmp_path, with_just=False)))

    assert result.returncode == 0, result.stderr
    assert "typecheck: uv run basedpyright" in result.stdout
    assert "just lint" not in result.stdout
    note = next(line for line in result.stdout.splitlines() if line.startswith("note:"))
    assert "`just` is not installed" in note
    assert "lint, typecheck, test" in note


def test_justfile_without_just_and_without_pyproject_uses_bare_tools(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path, justfile=_FULL_JUST)

    result = _resolve(project, _env(_bin_dir(tmp_path, with_just=False)))

    assert "lint:      ruff check --fix -- <touched> && ruff format -- <touched>" in result.stdout
    assert "`just` is not installed" in result.stdout


def test_irrelevant_justfile_without_just_adds_no_note(tmp_path: Path) -> None:
    project = _project(tmp_path, justfile="build:\n    @true\n")

    result = _resolve(project, _env(_bin_dir(tmp_path, with_just=False)))

    assert "justfile" not in result.stdout
    assert "no project gate found" in result.stdout


def test_makefile_triplet_ignores_a_justfile_when_just_is_missing(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path, Makefile=_FULL, justfile=_FULL_JUST)

    result = _resolve(project, _env(_bin_dir(tmp_path, with_just=False)))

    assert "typecheck: make typecheck" in result.stdout
    assert "note:" not in result.stdout


def test_justfile_that_just_rejects_falls_back_with_a_note(tmp_path: Path) -> None:
    project = _project(
        tmp_path, justfile="lint:\n  oops\n", **{"pyproject.toml": "[tool.ruff]\n"}
    )
    dump = _dump(tmp_path, {})

    result = _resolve(
        project,
        _env(
            _bin_dir(tmp_path, with_just=True),
            JUST_STUB_JSON=str(dump),
            JUST_STUB_REJECT="Unknown start of token",
        ),
    )

    assert "typecheck: uv run basedpyright" in result.stdout
    note = next(line for line in result.stdout.splitlines() if line.startswith("note:"))
    assert "Unknown start of token" in note


def test_required_parameter_disqualifies_a_recipe(tmp_path: Path) -> None:
    project = _project(
        tmp_path, justfile=_FULL_JUST, **{"pyproject.toml": "[tool.ruff]\n"}
    )
    dump = _dump(
        tmp_path,
        {
            "lint": _recipe(("path", "singular", "src")),
            "typecheck": _recipe(("flags", "star", None)),
            "test": _recipe(("target", "singular", None)),
        },
    )

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert "typecheck: uv run basedpyright" in result.stdout


def test_defaulted_and_star_parameters_still_qualify(tmp_path: Path) -> None:
    project = _project(tmp_path, justfile=_FULL_JUST)
    dump = _dump(
        tmp_path,
        {
            "lint": _recipe(("path", "singular", "src")),
            "typecheck": _recipe(("flags", "star", None)),
            "test": _recipe(("a", "singular", "x"), ("rest", "star", None)),
        },
    )

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert "typecheck: just typecheck" in result.stdout


def test_private_recipe_does_not_count(tmp_path: Path) -> None:
    project = _project(
        tmp_path, justfile=_FULL_JUST, **{"pyproject.toml": "[tool.ruff]\n"}
    )
    dump = _dump(
        tmp_path,
        {"lint": _recipe(), "typecheck": _recipe(private=True), "test": _recipe()},
    )

    result = _resolve(
        project, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert "typecheck: uv run basedpyright" in result.stdout


def _helper(justfile: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [shutil.which("python3") or "python3", "-I", str(_HELPER), str(justfile)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


_TRICKY = """\
set shell := ["bash", "-c"]
alias t := typecheck
export FLAG := 'lint: not a recipe'
banner := '''
fake-recipe:
'''

default:
    @echo hi

[private]
lint:
    true

[group('qa')]
typecheck path='src' *flags: lint
    true

test target:
    true

format +files:
    true

@gate: typecheck
    true

check a="x:y" b=env('Z', 'q'): default && default
    true

_hidden:
    true
"""


def test_parser_handles_attributes_parameters_and_strings(tmp_path: Path) -> None:
    justfile = tmp_path / "justfile"
    justfile.write_text(_TRICKY, encoding="utf-8")

    result = _helper(justfile, _env(_bin_dir(tmp_path, with_just=False)))

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "engine: parser",
        "usable: check default gate typecheck",
    ]


def test_helper_reads_the_stub_json_when_just_is_present(tmp_path: Path) -> None:
    justfile = tmp_path / "justfile"
    justfile.write_text(_TRICKY, encoding="utf-8")
    dump = _dump(tmp_path, {"lint": _recipe(), "test": _recipe(("t", "plus", None))})

    result = _helper(
        justfile, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert result.stdout.splitlines() == ["engine: just", "usable: lint"]


def test_helper_reports_an_unreadable_file(tmp_path: Path) -> None:
    result = _helper(tmp_path / "missing", _env(_bin_dir(tmp_path, with_just=False)))

    assert result.returncode == 3
    assert "cannot read" in result.stderr


@pytest.mark.skipif(
    shutil.which("just") is None,
    reason=(
        "missing tool: just (install it with your package manager; "
        "mise.toml does not pin it)"
    ),
)
def test_real_just_and_parser_agree_on_the_tricky_justfile(tmp_path: Path) -> None:
    justfile = tmp_path / "justfile"
    justfile.write_text(_TRICKY, encoding="utf-8")

    real = _helper(justfile, dict(os.environ))
    parsed = _helper(justfile, _env(_bin_dir(tmp_path, with_just=False)))

    assert real.stdout.splitlines()[0] == "engine: just"
    assert real.stdout.splitlines()[1] == parsed.stdout.splitlines()[1]


@pytest.mark.parametrize(
    "script", [_COARSE, _CODEX, _GROK], ids=["claude", "codex", "grok"]
)
def test_stop_hook_runs_the_justfile_typecheck_recipe(
    tmp_path: Path, script: Path
) -> None:
    repo = _hook_repo(tmp_path, _FULL_JUST)
    dump = _dump(tmp_path, _full_recipes())
    log = tmp_path / "just.log"
    bin_dir = _bin_dir(tmp_path, with_just=True)

    result = _run_stop(
        repo,
        script,
        {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "JUST_STUB_JSON": str(dump),
            "JUST_STUB_OUT": "TYPE_ERROR_HERE",
            "JUST_STUB_RC": "1",
            "JUST_STUB_LOG": str(log),
        },
    )

    assert result.returncode == 0, result.stderr
    assert "TYPE_ERROR_HERE" in result.stdout
    assert "just typecheck" in result.stdout
    assert log.read_text(encoding="utf-8").strip() == "just typecheck"


def test_stop_hook_is_silent_when_the_justfile_cannot_be_used(tmp_path: Path) -> None:
    repo = _hook_repo(tmp_path, _FULL_JUST)
    # No `just` on PATH: the resolver falls back to the bare tools, which are also absent,
    # so the hook has nothing it may run.
    result = _run_stop(
        repo, _COARSE, {"PATH": str(_bin_dir(tmp_path, with_just=False))}
    )

    assert result.returncode == 0
    assert result.stdout == ""


def test_stop_hook_passing_justfile_typecheck_is_silent(tmp_path: Path) -> None:
    repo = _hook_repo(tmp_path, _FULL_JUST)
    dump = _dump(tmp_path, _full_recipes())
    bin_dir = _bin_dir(tmp_path, with_just=True)

    result = _run_stop(
        repo,
        _COARSE,
        {"PATH": f"{bin_dir}:{os.environ['PATH']}", "JUST_STUB_JSON": str(dump)},
    )

    assert result.returncode == 0
    assert result.stdout == ""
