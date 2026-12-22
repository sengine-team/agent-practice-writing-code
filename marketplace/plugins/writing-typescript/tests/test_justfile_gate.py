"""A justfile named in `[gate]` is a gate source: resolve_gate.sh and the Stop hook."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
RESOLVER = PLUGIN_ROOT / "skills/writing-typescript/resolve_gate.sh"
COARSE = PLUGIN_ROOT / "hooks/common/coarse_typecheck.sh"
LEDGER = PLUGIN_ROOT / "hooks/common/ts_touch_ledger.py"

_JUSTFILE = "lint:\n    @true\ntypecheck:\n    @true\ntest:\n    @true\n"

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


def _recipe(*parameters: tuple[str, str, object]) -> dict[str, object]:
    return {
        "private": False,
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
    for name in (
        "bash",
        "python3",
        "sed",
        "grep",
        "head",
        "dirname",
        "cat",
        "git",
        "realpath",
    ):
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


def _package(tmp_path: Path, toml: str, justfile: str | None = _JUSTFILE) -> Path:
    root = tmp_path / "pkg"
    (root / "src").mkdir(parents=True)
    (root / "package.json").write_text(
        '{"packageManager":"npm@10","scripts":{}}', encoding="utf-8"
    )
    (root / "typescript-conventions.toml").write_text(toml, encoding="utf-8")
    if justfile is not None:
        (root / "justfile").write_text(justfile, encoding="utf-8")
    target = root / "src/index.ts"
    target.write_text("export {};\n", encoding="utf-8")
    return target


def _resolve(target: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [shutil.which("bash") or "bash", str(RESOLVER), str(target)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def _full() -> dict[str, dict[str, object]]:
    return {name: _recipe() for name in ("lint", "typecheck", "test")}


def test_justfile_gate_prints_just_recipes(tmp_path: Path) -> None:
    target = _package(tmp_path, '[gate]\njustfile = "justfile"\n')
    dump = _dump(tmp_path, {**_full(), "format": _recipe()})

    result = _resolve(
        target, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[1:] == [
        "manager: just",
        "format: just --justfile justfile format",
        "lint: just --justfile justfile lint",
        "typecheck: just --justfile justfile typecheck",
        "test: just --justfile justfile test",
    ]


def test_justfile_gate_without_just_is_an_error_not_a_fallback(tmp_path: Path) -> None:
    target = _package(tmp_path, '[gate]\njustfile = "justfile"\n')

    result = _resolve(target, _env(_bin_dir(tmp_path, with_just=False)))

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == "error: justfile gate needs just, which is not on PATH\n"


def test_justfile_gate_with_a_required_parameter_is_rejected(tmp_path: Path) -> None:
    target = _package(tmp_path, '[gate]\njustfile = "justfile"\n')
    recipes = _full()
    recipes["typecheck"] = _recipe(("path", "singular", None))
    dump = _dump(tmp_path, recipes)

    result = _resolve(
        target, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert result.returncode == 2
    assert "missing required recipes" in result.stderr


def test_justfile_gate_accepts_defaulted_parameters(tmp_path: Path) -> None:
    target = _package(tmp_path, '[gate]\njustfile = "justfile"\n')
    recipes = _full()
    recipes["typecheck"] = _recipe(("path", "singular", "src"), ("rest", "star", None))
    dump = _dump(tmp_path, recipes)

    result = _resolve(
        target, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert result.returncode == 0, result.stderr


def test_justfile_rejected_by_just_is_an_error(tmp_path: Path) -> None:
    target = _package(tmp_path, '[gate]\njustfile = "justfile"\n')
    dump = _dump(tmp_path, {})

    result = _resolve(
        target,
        _env(
            _bin_dir(tmp_path, with_just=True),
            JUST_STUB_JSON=str(dump),
            JUST_STUB_REJECT="Unknown start of token",
        ),
    )

    assert result.returncode == 2
    assert "Unknown start of token" in result.stderr
    assert len(result.stderr.splitlines()) == 1


@pytest.mark.parametrize(
    "toml",
    [
        '[gate]\njustfile = "justfile"\nmakefile = "Makefile"\n',
        '[gate]\njustfile = "justfile"\nlint_script = "lint"\n',
        '[gate]\njustfile = "../justfile"\n',
        '[gate]\njustfile = "other.just"\n',
    ],
)
def test_mixed_or_misnamed_justfile_gate_is_rejected(tmp_path: Path, toml: str) -> None:
    target = _package(tmp_path, toml)
    dump = _dump(tmp_path, _full())

    result = _resolve(
        target, _env(_bin_dir(tmp_path, with_just=True), JUST_STUB_JSON=str(dump))
    )

    assert result.returncode == 2
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1


def test_missing_justfile_is_rejected(tmp_path: Path) -> None:
    target = _package(tmp_path, '[gate]\njustfile = "justfile"\n', justfile=None)

    result = _resolve(target, _env(_bin_dir(tmp_path, with_just=True)))

    assert result.returncode == 2
    assert "configured justfile is missing" in result.stderr


def test_stop_runs_the_printed_just_typecheck(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude/writing-typescript-gate.local").touch()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        "#!/bin/sh\nprintf 'root: %s\\nmanager: just\\nlint: just lint\\ntypecheck: just typecheck\\ntest: just test\\n' \"$1\"\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    bin_dir = _bin_dir(tmp_path, with_just=True)
    log = tmp_path / "just.log"
    event = {"session_id": "session"}
    env = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "WRITING_TYPESCRIPT_GATE_RESOLVER": str(resolver),
        "WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(tmp_path / "state"),
        "WRITING_TYPESCRIPT_HOOK_HOST": "claude",
        "JUST_STUB_OUT": "TYPE_ERROR_HERE",
        "JUST_STUB_RC": "1",
        "JUST_STUB_LOG": str(log),
    }
    subprocess.run(
        ["python3", str(LEDGER), "record", str(repo)],
        input=json.dumps(event),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )

    result = subprocess.run(
        ["bash", str(COARSE)],
        input=json.dumps(event),
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "TYPE_ERROR_HERE" in result.stdout
    assert "just typecheck" in result.stdout
    assert log.read_text(encoding="utf-8").strip() == "just typecheck"


def test_stop_is_silent_when_just_vanished_from_path(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude/writing-typescript-gate.local").touch()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        "#!/bin/sh\nprintf 'root: %s\\nmanager: just\\ntypecheck: just typecheck\\n' \"$1\"\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    event = {"session_id": "session"}
    env = os.environ | {
        "PATH": str(_bin_dir(tmp_path, with_just=False)),
        "WRITING_TYPESCRIPT_GATE_RESOLVER": str(resolver),
        "WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(tmp_path / "state"),
        "WRITING_TYPESCRIPT_HOOK_HOST": "claude",
    }
    subprocess.run(
        ["python3", str(LEDGER), "record", str(repo)],
        input=json.dumps(event),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )

    result = subprocess.run(
        ["bash", str(COARSE)],
        input=json.dumps(event),
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""
