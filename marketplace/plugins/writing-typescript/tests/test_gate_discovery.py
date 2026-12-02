# GENERATED FILE. Do not edit.
# Source: marketplace/shared/hooks/gate_discovery_tests.py.tmpl
# Regenerate with: just hooks
"""The gate ladder: explicit declaration, known runners, custom-setup evidence, defaults.

Runs resolve_gate.sh against throwaway projects. Runner executables are stubs on a PATH that
holds only what the resolver needs, so every rung can be tested whether or not mise, task,
nox and the rest are installed.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path
    from types import ModuleType

_LANG = "writing-typescript".removeprefix("writing-")
_SKILL = PLUGIN_DIR / "skills" / "writing-typescript"
_GATE = _SKILL / "resolve_gate.sh"
_DISCOVERY = _SKILL / "gate_discovery.py"
_STOP = PLUGIN_DIR / "hooks" / "common" / "coarse_typecheck.sh"
_LEDGER = PLUGIN_DIR / "hooks" / "common" / "ts_touch_ledger.py"

_CONVENTIONS = f"{_LANG}-conventions.toml"
_DEFAULTS_NOTE = "no project gate found; using defaults"
_BASE_TOOLS = (
    "bash",
    "python3",
    "sed",
    "grep",
    "head",
    "dirname",
    "cat",
    "git",
    "make",
)
_STUB = '#!/bin/sh\necho "$0 $*" >> "${STUB_LOG:-/dev/null}"\nexit 0\n'

_MAKE_FULL = "lint:\n\t@true\ntypecheck:\n\t@true\ntest:\n\t@true\n"
_MISE_FULL = '[tasks]\nlint = "x"\ntypecheck = "x"\ntest = "x"\n'
_TASK_FULL = (
    "version: '3'\ntasks:\n  lint:\n    cmds: [x]\n  typecheck:\n    cmds: [x]\n"
    "  test:\n    cmds: [x]\n"
)


def _discovery() -> ModuleType:
    """Load the rendered resolver module under a stable name."""
    spec = importlib.util.spec_from_file_location("gate_discovery", _DISCOVERY)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["gate_discovery"] = module
    spec.loader.exec_module(module)
    return module


_PROFILE = _discovery().PROFILES[_LANG]
_ROLES: tuple[str, ...] = _PROFILE.required_roles
_ROLE = "typecheck" if "typecheck" in _ROLES else "lint"
_NEEDS_TYPECHECK = "typecheck" in _ROLES


def _bin(tmp_path: Path, *stubs: str) -> Path:
    """A PATH with the basics plus a stub executable for each name in *stubs*."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name in _BASE_TOOLS:
        found = shutil.which(name)
        assert found is not None, name
        if not (bin_dir / name).exists():
            (bin_dir / name).symlink_to(found)
    for name in stubs:
        stub = bin_dir / name
        stub.write_text(_STUB, encoding="utf-8")
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    return bin_dir


def _project(tmp_path: Path, files: dict[str, str] | None = None) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    for name, text in (files or {}).items():
        path = project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if _LANG == "typescript":
        # The the typescript plugin resolver needs a package root; a lockfile names the package manager.
        for name, text in (("package.json", "{}"), ("pnpm-lock.yaml", "")):
            if not (project / name).exists():
                (project / name).write_text(text, encoding="utf-8")
    return project


def _script(project: Path, rel: str, body: str = "#!/bin/sh\nexit 0\n") -> None:
    path = project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def _resolve(project: Path, bin_dir: Path) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "PATH"}
    env["PATH"] = str(bin_dir)
    return subprocess.run(
        ["bash", str(_GATE), str(project)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def _parsed(out: str) -> dict[str, list[str]]:
    """Group `key: value` lines by key, keeping the order of repeats."""
    found: dict[str, list[str]] = {}
    for line in out.splitlines():
        match = re.match(r"^(\w+):\s*(.*)$", line)
        if match:
            found.setdefault(match.group(1), []).append(match.group(2))
    return found


def test_shell_just_discovery_never_invokes_runner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path, {"justfile": "syntax:\nlint:\ntest:\n"})
    bin_dir = _bin(tmp_path, "just")
    log = tmp_path / "just-execution.log"
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv("STUB_LOG", str(log))
    runner = _discovery().just_runner(project, [], lang="bash")
    assert runner is not None
    assert runner.names == frozenset({"syntax", "lint", "test"})
    assert not log.exists()


def _commands(out: str) -> list[str]:
    """Every resolved lint, typecheck and test command, whichever runner it came from."""
    parsed = _parsed(out)
    return [
        value for key in ("lint", "typecheck", "test") for value in parsed.get(key, [])
    ]


def _first(out: str, key: str) -> str:
    return _parsed(out).get(key, [""])[0]


def _source(out: str) -> str:
    # The the typescript plugin resolver reports the runner on its `manager:` line.
    return _first(out, "manager" if _LANG == "typescript" else "source")


def _default_bins(project: Path) -> None:
    """Local binaries that let the the typescript plugin defaults resolve; other languages need none."""
    if _LANG == "typescript":
        for tool in ("eslint", "tsc", "vitest"):
            _script(project, f"node_modules/.bin/{tool}")


def _ok(result: subprocess.CompletedProcess[str]) -> str:
    assert result.returncode == 0, result.stderr
    return result.stdout


# --- rung 1: explicit declaration --------------------------------------------------------


def _explicit_toml(**commands: str) -> str:
    body = "".join(f'{key} = "{value}"\n' for key, value in commands.items())
    return f"[gate]\n{body}"


def test_explicit_commands_win_over_every_runner(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        {
            _CONVENTIONS: _explicit_toml(
                lint="./ci/lint", typecheck="./ci/types", test="./ci/test"
            ),
            "Makefile": _MAKE_FULL,
            "mise.toml": _MISE_FULL,
        },
    )

    out = _ok(_resolve(project, _bin(tmp_path, "mise")))

    assert _source(out) == "explicit"
    assert _first(out, "lint") == "./ci/lint"
    assert _first(out, "test") == "./ci/test"
    if _NEEDS_TYPECHECK:
        assert _first(out, "typecheck") == "./ci/types"
    # Check the resolved commands, not the raw text: the temp path may contain "make" or "mise".
    for command in _commands(out):
        assert command.split()[0] not in {"make", "mise"}, command


@pytest.mark.skipif(
    _LANG == "typescript",
    reason="typescript looks for its file at or below the package root",
)
def test_explicit_commands_may_be_declared_in_a_parent_up_to_the_git_root(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    (root / _CONVENTIONS).write_text(
        _explicit_toml(lint="./l", typecheck="./t", test="./x"), encoding="utf-8"
    )
    inner = root / "pkg"
    inner.mkdir()

    out = _ok(_resolve(inner, _bin(tmp_path)))

    assert _first(out, "lint") == "./l"


def test_malformed_conventions_block_available_make_gate(tmp_path: Path) -> None:
    project = _project(tmp_path, {_CONVENTIONS: "[gate\n", "Makefile": _MAKE_FULL})
    result = _resolve(project, _bin(tmp_path))
    assert result.returncode == 2
    assert "make lint" not in result.stdout
    if _LANG in {"python", "rust"}:
        assert _CONVENTIONS in result.stderr


def test_named_justfile_executes_selected_recipe(tmp_path: Path) -> None:
    if shutil.which("just") is None:
        pytest.skip(
            "missing tool: just (install it with your package manager; "
            "mise.toml does not pin it)"
        )
    recipes = (
        "lint:\n    @true\ntypecheck:\n    @true\nfmt:\n    @true\ntest:\n    @echo "
    )
    project = _project(
        tmp_path,
        {
            _CONVENTIONS: '[gate]\njustfile = "Justfile"\n',
            "justfile": recipes + "other\n",
            "Justfile": recipes + "selected\n",
        },
    )
    output = subprocess.run(
        ["bash", str(_GATE), str(project)], check=True, text=True, capture_output=True
    )
    command = _first(output.stdout, "test")
    assert command == "just --justfile Justfile test"
    result = subprocess.run(
        command.split(), cwd=project, check=True, text=True, capture_output=True
    )
    assert result.stdout.strip() == "selected"


def test_explicit_gate_missing_a_command_is_an_error(tmp_path: Path) -> None:
    project = _project(tmp_path, {_CONVENTIONS: _explicit_toml(lint="./l")})

    result = _resolve(project, _bin(tmp_path))

    assert result.returncode == 2
    assert "[gate] is incomplete" in result.stderr


def test_explicit_gate_may_not_mix_a_named_runner_with_commands(tmp_path: Path) -> None:
    if _LANG == "typescript":
        pytest.skip("typescript validates makefile and justfile keys in the shell")
    project = _project(
        tmp_path,
        {
            _CONVENTIONS: '[gate]\nmakefile = "Makefile"\nlint = "./l"\n',
            "Makefile": _MAKE_FULL,
        },
    )

    result = _resolve(project, _bin(tmp_path))

    assert result.returncode == 2
    assert "cannot mix" in result.stderr


def test_explicit_makefile_must_define_the_full_set(tmp_path: Path) -> None:
    if _LANG == "typescript":
        pytest.skip("typescript validates makefile and justfile keys in the shell")
    project = _project(
        tmp_path,
        {
            _CONVENTIONS: '[gate]\nmakefile = "Makefile"\n',
            "Makefile": "lint:\n\t@true\n",
        },
    )

    result = _resolve(project, _bin(tmp_path))

    assert result.returncode == 2
    assert "missing required recipes" in result.stderr


# --- rung 2: known runners, in order -------------------------------------------------------


def test_makefile_beats_mise_and_mise_beats_taskfile(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        {"Makefile": _MAKE_FULL, "mise.toml": _MISE_FULL, "Taskfile.yml": _TASK_FULL},
    )
    bin_dir = _bin(tmp_path, "mise", "task")

    assert _first(_ok(_resolve(project, bin_dir)), "lint") == "make lint"

    (project / "Makefile").unlink()
    out = _ok(_resolve(project, bin_dir))
    assert _source(out) == "mise"
    assert _first(out, "lint") == "mise run lint"

    (project / "mise.toml").unlink()
    out = _ok(_resolve(project, bin_dir))
    assert _source(out) == "task"
    assert _first(out, "lint") == "task lint"


@pytest.mark.parametrize(
    "name", ["mise.toml", ".mise.toml", "mise/config.toml", ".mise/config.toml"]
)
def test_mise_task_tables_are_read_from_every_config_name(
    tmp_path: Path, name: str
) -> None:
    project = _project(tmp_path, {name: _MISE_FULL})

    out = _ok(_resolve(project, _bin(tmp_path, "mise")))

    assert _first(out, "test") == "mise run test"


def test_mise_file_tasks_use_their_name_without_extension(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _script(project, "mise-tasks/lint.sh")
    _script(project, ".mise/tasks/typecheck")
    _script(project, "mise-tasks/test")

    out = _ok(_resolve(project, _bin(tmp_path, "mise")))

    assert _source(out) == "mise"
    assert _first(out, "lint") == "mise run lint"
    assert _first(out, "test") == "mise run test"


def test_mise_file_tasks_in_folders_are_named_with_colons(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _script(project, "mise-tasks/test/unit.sh")
    module = _discovery()

    runner = module.mise_runner(project)

    assert runner is not None
    assert runner.names == {"test:unit"}


def test_runner_without_its_executable_is_noted_and_skipped(tmp_path: Path) -> None:
    project = _project(tmp_path, {"mise.toml": _MISE_FULL, "Taskfile.yml": _TASK_FULL})

    out = _ok(_resolve(project, _bin(tmp_path, "task")))

    assert _source(out) == "task"
    note = next(n for n in _parsed(out)["note"] if "mise" in n)
    assert "`mise` is not installed" in note
    assert "lint" in note


def test_runner_without_executable_and_no_fallback_runner_uses_defaults(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path, {"mise.toml": _MISE_FULL})
    _default_bins(project)

    out = _ok(_resolve(project, _bin(tmp_path)))

    assert "mise run" not in out
    assert any("`mise` is not installed" in n for n in _parsed(out)["note"])
    assert _DEFAULTS_NOTE in _parsed(out)["note"]


def test_taskfile_skips_tasks_that_need_arguments_or_are_internal(
    tmp_path: Path,
) -> None:
    taskfile = (
        "version: '3'\ntasks:\n  lint:\n    cmds: [x]\n  typecheck:\n    internal: true\n"
        "    cmds: [x]\n  test:\n    requires:\n      vars: [AREA]\n    cmds: [x]\n"
    )
    project = _project(tmp_path, {"Taskfile.yaml": taskfile})
    _default_bins(project)

    out = _ok(_resolve(project, _bin(tmp_path, "task")))

    assert "task lint" not in out
    assert _DEFAULTS_NOTE in _parsed(out)["note"]


def test_taskfile_gate_task_stands_in_for_the_set(tmp_path: Path) -> None:
    if not _NEEDS_TYPECHECK:
        pytest.skip("this plugin needs lint and test, not a single gate")
    project = _project(
        tmp_path, {"Taskfile.yml": "version: '3'\ntasks:\n  check:\n    cmds: [x]\n"}
    )

    out = _ok(_resolve(project, _bin(tmp_path, "task")))

    assert _first(out, "typecheck") == "task check"


@pytest.mark.skipif(_LANG != "python", reason="python runners only")
def test_python_runners_in_the_stated_order(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        {
            "noxfile.py": (
                "import nox\n\n@nox.session\ndef lint(s): ...\n\n"
                "@nox.session(name='typecheck')\ndef types_(s): ...\n\n"
                "@nox.session\ndef test(s): ...\n"
            ),
            "tox.ini": "[tox]\nenv_list = lint, typecheck, test\n",
            "pyproject.toml": (
                "[tool.poe.tasks]\nlint='x'\ntypecheck='x'\ntest='x'\n"
                "[tool.pdm.scripts]\nlint='x'\ntypecheck='x'\ntest='x'\n"
                "[tool.hatch.envs.default.scripts]\nlint='x'\ntypecheck='x'\ntest='x'\n"
            ),
        },
    )
    everything = _bin(tmp_path, "nox", "tox", "poe", "hatch", "pdm")

    expected = [
        ("nox", "nox -s lint", "noxfile.py"),
        ("tox", "tox -e lint", "tox.ini"),
        ("poe", "poe lint", "pyproject.toml"),
        ("hatch", "hatch run lint", "pyproject.toml"),
        ("pdm", "pdm run lint", "pyproject.toml"),
    ]
    for runner, lint, _ in expected:
        out = _ok(_resolve(project, everything))
        assert _source(out) == runner
        assert _first(out, "lint") == lint
        if runner == "nox":
            assert _first(out, "typecheck") == "nox -s typecheck"
        (everything / runner).unlink()

    assert _DEFAULTS_NOTE in _parsed(_ok(_resolve(project, everything)))["note"]


@pytest.mark.skipif(_LANG != "python", reason="python runners only")
def test_tox_toml_and_hatch_environment_scripts(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        {
            "tox.toml": 'env_list = ["lint", "typecheck", "test"]\n',
        },
    )
    out = _ok(_resolve(project, _bin(tmp_path, "tox")))
    assert _first(out, "typecheck") == "tox -e typecheck"

    (project / "tox.toml").unlink()
    (project / "pyproject.toml").write_text(
        "[tool.hatch.envs.ci.scripts]\nlint='x'\ntypecheck='x'\ntest='x'\n",
        encoding="utf-8",
    )
    out = _ok(_resolve(project, _bin(tmp_path, "hatch")))
    assert _first(out, "test") == "hatch run ci:test"


@pytest.mark.skipif(_LANG != "rust", reason="rust runners only")
def test_cargo_alias_and_xtask_runners(tmp_path: Path) -> None:
    project = _project(
        tmp_path, {".cargo/config.toml": '[alias]\nlint = "clippy --all-targets"\n'}
    )
    out = _ok(_resolve(project, _bin(tmp_path, "cargo")))
    assert _source(out) == "cargo-alias"
    assert _first(out, "lint") == "cargo lint"
    assert _first(out, "test") == "cargo test"

    (project / ".cargo/config.toml").unlink()
    (project / "xtask/src").mkdir(parents=True)
    (project / "xtask/Cargo.toml").write_text(
        '[package]\nname = "xtask"\n', encoding="utf-8"
    )
    (project / "xtask/src/main.rs").write_text(
        'fn main() { match "x" { "lint" => {}, "test" => {}, _ => {} } }\n',
        encoding="utf-8",
    )
    out = _ok(_resolve(project, _bin(tmp_path, "cargo")))
    assert _source(out) == "xtask"
    assert _first(out, "lint") == "cargo run --package xtask -- lint"


@pytest.mark.skipif(_LANG != "typescript", reason="package.json scripts only")
def test_typescript_runner_beats_package_scripts_and_scripts_beat_defaults(
    tmp_path: Path,
) -> None:
    scripts = {"lint": "x", "typecheck": "x", "test": "x"}
    project = _project(tmp_path, {"package.json": json.dumps({"scripts": scripts})})

    out = _ok(_resolve(project, _bin(tmp_path)))
    assert _first(out, "lint") == "pnpm run lint"

    (project / "Makefile").write_text(_MAKE_FULL, encoding="utf-8")
    out = _ok(_resolve(project, _bin(tmp_path)))
    assert _first(out, "lint") == "make lint"


# --- rung 3: evidence of a custom setup --------------------------------------------------------


def test_one_clearly_named_script_per_role_is_used(tmp_path: Path) -> None:
    project = _project(tmp_path)
    for role in ("lint", "typecheck", "test"):
        _script(project, f"scripts/{role}.sh")

    out = _ok(_resolve(project, _bin(tmp_path)))

    assert _source(out) == "script"
    assert _first(out, "lint") == "./scripts/lint.sh"
    assert _first(out, "test") == "./scripts/test.sh"
    assert "ask" not in _parsed(out)


def test_one_gate_script_stands_in_for_the_set(tmp_path: Path) -> None:
    if not _NEEDS_TYPECHECK:
        pytest.skip("this plugin needs lint and test, not a single gate")
    project = _project(tmp_path)
    _script(project, "bin/check")

    out = _ok(_resolve(project, _bin(tmp_path)))

    assert _source(out) == "script"
    assert _first(out, "typecheck") == "./bin/check"


def test_two_scripts_for_one_role_are_reported_and_nothing_is_guessed(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path)
    _script(project, "scripts/test.sh")
    _script(project, "tools/test")
    _script(project, "scripts/lint.sh")
    _default_bins(project)

    out = _ok(_resolve(project, _bin(tmp_path)))
    found = _parsed(out)

    assert "lint" not in found
    assert "test" not in found
    assert "typecheck" not in found
    candidates = " ".join(found["candidate"])
    assert "./scripts/test.sh" in candidates
    assert "./tools/test" in candidates
    assert "ask the owner" in found["ask"][0]
    assert _CONVENTIONS in found["ask"][0]
    assert _DEFAULTS_NOTE not in found.get("note", [])


def test_partial_script_set_is_ambiguous_too(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _script(project, "scripts/lint.sh")
    _script(project, "scripts/ci.sh")
    _default_bins(project)

    found = _parsed(_ok(_resolve(project, _bin(tmp_path))))

    assert "ask" in found
    assert "typecheck" not in found


def test_non_executable_and_unrelated_scripts_are_ignored(tmp_path: Path) -> None:
    project = _project(
        tmp_path, {"scripts/lint.sh": "#!/bin/sh\n", "scripts/deploy.sh": "x"}
    )
    _script(project, "scripts/release.sh")
    _default_bins(project)

    found = _parsed(_ok(_resolve(project, _bin(tmp_path))))

    assert "ask" not in found
    assert _DEFAULTS_NOTE in found["note"]


def test_ci_steps_and_readme_commands_are_reported_but_defaults_still_print(
    tmp_path: Path,
) -> None:
    workflow = (
        "jobs:\n  check:\n    steps:\n      - name: Lint things\n        run: ruff check .\n"
        "      - uses: actions/checkout@v4\n      - run: |\n          pytest -q\n"
        "          touch EXECUTED\n"
    )
    project = _project(
        tmp_path,
        {
            ".github/workflows/ci.yml": workflow,
            ".gitlab-ci.yml": "lint:\n  script:\n    - mypy src\n",
            "README.md": "# App\n## Running the tests\nUse `make test` before a push.\n\n"
            "    uv run pytest\n\n## License\nMIT, run `eslint` never.\n",
        },
    )
    _default_bins(project)

    out = _ok(_resolve(project, _bin(tmp_path)))
    found = _parsed(out)
    candidates = "\n".join(found["candidate"])

    assert "ci: .github/workflows/ci.yml: ruff check ." in candidates
    assert "ci: .github/workflows/ci.yml: pytest -q" in candidates
    assert "ci: .gitlab-ci.yml: mypy src" in candidates
    assert "doc: README.md under 'Running the tests': make test" in candidates
    assert "doc: README.md under 'Running the tests': uv run pytest" in candidates
    assert "eslint never" not in candidates
    assert "actions/checkout" not in candidates
    assert _DEFAULTS_NOTE in found["note"]
    assert not (project / "EXECUTED").exists()


def test_nothing_found_says_so_and_prints_the_defaults(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _default_bins(project)

    out = _ok(_resolve(project, _bin(tmp_path)))
    found = _parsed(out)

    assert _DEFAULTS_NOTE in found["note"]
    assert "lint" in found
    assert "candidate" not in found


def test_a_runner_beats_scripts(tmp_path: Path) -> None:
    project = _project(tmp_path, {"Makefile": _MAKE_FULL})
    for role in ("lint", "typecheck", "test"):
        _script(project, f"scripts/{role}.sh")

    assert _first(_ok(_resolve(project, _bin(tmp_path))), "lint") == "make lint"


# --- the end-of-session hook follows the same lines ----------------------------------------------


def _stop(
    tmp_path: Path,
    printed: str,
    *,
    bin_dir: Path,
    scripts: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the Stop hook against a fake resolver that prints *printed*."""
    repo = tmp_path / "repo"
    repo.mkdir()
    for rel, body in (scripts or {}).items():
        _script(repo, rel, body)
    git = ["git", "-c", "user.email=t@t", "-c", "user.name=t"]
    subprocess.run([*git, "init", "-q"], cwd=repo, check=True)
    marker = repo / ".claude" / "writing-typescript-gate.local"
    marker.parent.mkdir()
    marker.write_text("", encoding="utf-8")
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(f"#!/bin/sh\ncat <<'EOF'\n{printed}\nEOF\n", encoding="utf-8")
    resolver.chmod(0o755)
    event = {"session_id": "s"}
    env = {
        **{k: v for k, v in os.environ.items() if k != "PATH"},
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "WRITING_TYPESCRIPT_GATE_RESOLVER": str(resolver),
        "WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(tmp_path / "state"),
        "WRITING_TYPESCRIPT_HOOK_HOST": "claude",
        "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR),
    }
    subprocess.run(
        ["python3", str(_LEDGER), "record", str(repo)],
        input=json.dumps(event),
        text=True,
        env=env,
        check=True,
        capture_output=True,
    )
    return subprocess.run(
        ["bash", str(_STOP)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env=env,
        cwd=repo,
        check=False,
    )


def _failing_tool(bin_dir: Path, name: str) -> None:
    tool = bin_dir / name
    tool.write_text("#!/bin/sh\necho CHECK_FAILED\nexit 1\n", encoding="utf-8")
    tool.chmod(0o755)


@pytest.mark.parametrize("runner", ["mise run", "task", "nox -s", "poe", "pdm run"])
def test_hook_runs_a_discovered_runner_when_its_executable_is_installed(
    tmp_path: Path, runner: str
) -> None:
    bin_dir = _bin(tmp_path)
    _failing_tool(bin_dir, runner.split()[0])
    root = tmp_path / "repo"
    printed = f"root: {root}\nmanager: x\n{_ROLE}: {runner} {_ROLE}"

    result = _stop(tmp_path, printed, bin_dir=bin_dir)

    assert "CHECK_FAILED" in result.stdout
    assert f"{runner} {_ROLE}" in result.stdout


def test_hook_is_silent_when_the_runner_executable_is_missing(tmp_path: Path) -> None:
    bin_dir = _bin(tmp_path)
    root = tmp_path / "repo"
    printed = f"root: {root}\nmanager: x\n{_ROLE}: no-such-runner-xyz {_ROLE}"

    assert _stop(tmp_path, printed, bin_dir=bin_dir).stdout == ""


def test_hook_is_silent_when_discovery_printed_only_candidates(tmp_path: Path) -> None:
    bin_dir = _bin(tmp_path)
    root = tmp_path / "repo"
    printed = (
        f"root: {root}\nmanager: x\nsource: none\ncandidate: ci: ci.yml: pytest\n"
        "ask: ask the owner"
    )

    assert _stop(tmp_path, printed, bin_dir=bin_dir).stdout == ""


def test_hook_runs_a_repo_script_by_relative_path(tmp_path: Path) -> None:
    bin_dir = _bin(tmp_path)
    repo = tmp_path / "repo"
    printed = f"root: {repo}\nmanager: script\n{_ROLE}: ./scripts/{_ROLE}"

    result = _stop(
        tmp_path,
        printed,
        bin_dir=bin_dir,
        scripts={f"scripts/{_ROLE}": "#!/bin/sh\necho SCRIPT_FAILED\nexit 1\n"},
    )

    assert "SCRIPT_FAILED" in result.stdout


def test_helper_prints_nothing_to_run_for_an_empty_project(tmp_path: Path) -> None:
    project = tmp_path / "empty"
    project.mkdir()

    done = subprocess.run(
        ["python3", "-I", str(_DISCOVERY), "--lang", _LANG, "--root", str(project)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0
    assert done.stdout.strip() == "source: none"


# --- the per-language profile table ------------------------------------------------------------


def test_profiles_cover_every_language() -> None:
    assert set(_discovery().PROFILES) == {
        "python",
        "rust",
        "typescript",
        "cpp",
        "bash",
        "posix",
    }


def test_cpp_requires_lint_and_test_only() -> None:
    profiles = _discovery().PROFILES

    cpp = profiles["cpp"]
    assert cpp.required_roles == ("lint", "test")
    assert cpp.print_order == ("format", "lint", "test")
    assert cpp.format_label == "format"
    assert cpp.conventions_file == "cpp-conventions.toml"
    assert cpp.native_runners == ("cmake-preset",)
    assert cpp.cmake_aware
    assert not any(p.cmake_aware for name, p in profiles.items() if name != "cpp")
    assert profiles["rust"].format_label == "fmt"


def test_cpp_render_prints_format_before_lint_before_test() -> None:
    module = _discovery()
    result = module.Result(
        source="explicit",
        commands={"test": "t", "lint": "l", "format": "f"},
    )

    cpp = module.render(result, "cpp", "plain").splitlines()
    rust = module.render(result, "rust", "plain").splitlines()

    assert cpp == ["source: explicit", "format: f", "lint: l", "test: t"]
    assert rust == ["source: explicit", "fmt: f", "lint: l", "test: t"]


def test_justfile_skip_note_lists_a_fmt_recipe(tmp_path: Path) -> None:
    if _NEEDS_TYPECHECK:
        pytest.skip("this plugin lists its typecheck and gate recipes instead")
    project = _project(
        tmp_path,
        {"justfile": "fmt:\n    true\nlint:\n    true\ntest:\n    true\n"},
    )
    _default_bins(project)

    out = _ok(_resolve(project, _bin(tmp_path)))

    note = next(n for n in _parsed(out)["note"] if "`just` is not installed" in n)
    assert "defines fmt, lint, test" in note


def test_partial_makefile_is_named_in_a_note_with_the_missing_recipes(
    tmp_path: Path,
) -> None:
    roles = _discovery().PROFILES[_LANG].required_roles
    present, missing = roles[:-1], roles[-1]
    project = _project(
        tmp_path, {"Makefile": "".join(f"{role}:\n\t@true\n" for role in present)}
    )
    _default_bins(project)

    out = _ok(_resolve(project, _bin(tmp_path)))

    note = next(n for n in _parsed(out)["note"] if n.startswith("Makefile defines"))
    assert f"defines {', '.join(present)} but not {missing}" in note
    assert "makefile gate is not used" in note
    assert _DEFAULTS_NOTE in _parsed(out)["note"]


def test_complete_makefile_gets_no_partial_note(tmp_path: Path) -> None:
    roles = _discovery().PROFILES[_LANG].required_roles
    project = _project(
        tmp_path, {"Makefile": "".join(f"{role}:\n\t@true\n" for role in roles)}
    )

    out = _ok(_resolve(project, _bin(tmp_path)))

    assert _source(out) == "makefile"
    assert not any("gate is not used" in n for n in _parsed(out).get("note", []))
