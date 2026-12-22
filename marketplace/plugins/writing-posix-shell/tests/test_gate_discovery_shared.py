# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/gate_discovery_tests.py.tmpl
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

_LANG = "posix"
_SKILL = PLUGIN_DIR / "skills" / "writing-posix-shell"
_GATE = _SKILL / "resolve_gate.sh"
_DISCOVERY = _SKILL / "gate_discovery.py"
_STOP = PLUGIN_DIR / "hooks" / "common" / "coarse_check.sh"
_LEDGER = PLUGIN_DIR / "hooks" / "common" / "posix_shell_touch_ledger.py"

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
_CONVENTIONS = _PROFILE.conventions_file
_ROLE = "typecheck" if "typecheck" in _ROLES else "lint"
_NEEDS_TYPECHECK = "typecheck" in _ROLES
# The shell plugins read `[<profile>.gate]` and name their roles syntax, lint and test.
_IS_SHELL = _LANG in {"bash", "posix"}
_GATE_TABLE = f"{_LANG}.gate" if _IS_SHELL else "gate"
# A single gate recipe or script stands in for the set: typecheck, or test for the shells.
_GATE_ROLE = "typecheck" if _NEEDS_TYPECHECK else "test"
_SINGLE_GATE = _NEEDS_TYPECHECK or _IS_SHELL
# A role no scripted case below provides, so a partial set must leave it unresolved.
_UNSCRIPTED = next(
    (role for role in _ROLES if role not in {"lint", "test"}), "typecheck"
)
_SHELL_SKIP = (
    "the shell plugins read [<profile>.gate] and keep their own explicit-gate tests"
)
_MAKE_FULL = "".join(f"{role}:\n\t@true\n" for role in _ROLES)
_MISE_FULL = "[tasks]\n" + "".join(f'{role} = "x"\n' for role in _ROLES)
_TASK_FULL = "version: '3'\ntasks:\n" + "".join(
    f"  {role}:\n    cmds: [x]\n" for role in _ROLES
)
_CI_LINES = (
    ("shellcheck -x .", "bats -r tests", "shfmt -d .", "bats tests")
    if _IS_SHELL
    else ("ruff check .", "pytest -q", "mypy src", "uv run pytest")
)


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


def _ok_or_ask(result: subprocess.CompletedProcess[str]) -> str:
    """Like `_ok`, but the shell plugins exit 2 when discovery ends in an `ask:` line."""
    if _IS_SHELL and "ask:" in result.stdout:
        assert result.returncode == 2, result.stderr
        return result.stdout
    return _ok(result)


# --- rung 1: explicit declaration --------------------------------------------------------


def _explicit_toml(**commands: str) -> str:
    body = "".join(f'{key} = "{value}"\n' for key, value in commands.items())
    return f"[{_GATE_TABLE}]\n{body}"


def test_explicit_commands_win_over_every_runner(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        {
            _CONVENTIONS: _explicit_toml(**{role: f"./ci/{role}" for role in _ROLES}),
            "Makefile": _MAKE_FULL,
            "mise.toml": _MISE_FULL,
        },
    )

    out = _ok(_resolve(project, _bin(tmp_path, "mise")))

    assert _source(out) == "explicit"
    for role in _ROLES:
        assert _first(out, role) == f"./ci/{role}"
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
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / _CONVENTIONS).write_text(
        _explicit_toml(**{role: f"./{role}" for role in _ROLES}),
        encoding="utf-8",
    )
    inner = root / "pkg"
    inner.mkdir()

    out = _ok(_resolve(inner, _bin(tmp_path)))

    assert _first(out, "lint") == "./lint"


def test_malformed_conventions_block_available_make_gate(tmp_path: Path) -> None:
    project = _project(tmp_path, {_CONVENTIONS: "[gate\n", "Makefile": _MAKE_FULL})
    result = _resolve(project, _bin(tmp_path))
    assert result.returncode == 2
    assert "make lint" not in result.stdout
    if _LANG in {"python", "rust"}:
        assert _CONVENTIONS in result.stderr


@pytest.mark.skipif(_IS_SHELL, reason=_SHELL_SKIP)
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


@pytest.mark.skipif(_IS_SHELL, reason=_SHELL_SKIP)
def test_explicit_gate_missing_a_command_is_an_error(tmp_path: Path) -> None:
    project = _project(tmp_path, {_CONVENTIONS: _explicit_toml(lint="./l")})

    result = _resolve(project, _bin(tmp_path))

    assert result.returncode == 2
    assert "[gate] is incomplete" in result.stderr


@pytest.mark.skipif(_IS_SHELL, reason=_SHELL_SKIP)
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


@pytest.mark.skipif(_IS_SHELL, reason=_SHELL_SKIP)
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
    _script(project, f"mise-tasks/{_ROLES[0]}.sh")
    for role in _ROLES[1:-1]:
        _script(project, f".mise/tasks/{role}")
    _script(project, "mise-tasks/test")

    out = _ok(_resolve(project, _bin(tmp_path, "mise")))

    assert _source(out) == "mise"
    assert _first(out, _ROLES[0]) == f"mise run {_ROLES[0]}"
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

    if _IS_SHELL:
        # A recognized shell gate stays authoritative even without its runner.
        assert _source(out) == "mise"
        note = next(n for n in _parsed(out)["note"] if "mise" in n)
        assert "requires `mise`, which is not installed" in note
        return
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

    if _IS_SHELL:
        assert any("requires `mise`" in n for n in _parsed(out)["note"])
        assert _DEFAULTS_NOTE not in _parsed(out)["note"]
        return
    assert "mise run" not in out
    assert any("`mise` is not installed" in n for n in _parsed(out)["note"])
    assert _DEFAULTS_NOTE in _parsed(out)["note"]


def test_taskfile_skips_tasks_that_need_arguments_or_are_internal(
    tmp_path: Path,
) -> None:
    internal = "".join(
        f"  {role}:\n    internal: true\n    cmds: [x]\n" for role in _ROLES[1:-1]
    )
    taskfile = (
        f"version: '3'\ntasks:\n  {_ROLES[0]}:\n    cmds: [x]\n{internal}"
        "  test:\n    requires:\n      vars: [AREA]\n    cmds: [x]\n"
    )
    project = _project(tmp_path, {"Taskfile.yaml": taskfile})
    _default_bins(project)

    out = _ok(_resolve(project, _bin(tmp_path, "task")))

    assert f"task {_ROLES[0]}" not in out
    assert _DEFAULTS_NOTE in _parsed(out)["note"]


def test_taskfile_gate_task_stands_in_for_the_set(tmp_path: Path) -> None:
    if not _SINGLE_GATE:
        pytest.skip("this plugin needs lint and test, not a single gate")
    project = _project(
        tmp_path, {"Taskfile.yml": "version: '3'\ntasks:\n  check:\n    cmds: [x]\n"}
    )

    out = _ok(_resolve(project, _bin(tmp_path, "task")))

    assert _first(out, _GATE_ROLE) == "task check"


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
    for role in _ROLES:
        _script(project, f"scripts/{role}.sh")

    out = _ok(_resolve(project, _bin(tmp_path)))

    assert _source(out) == "script"
    assert _first(out, "lint") == "./scripts/lint.sh"
    assert _first(out, "test") == "./scripts/test.sh"
    assert "ask" not in _parsed(out)


def test_one_gate_script_stands_in_for_the_set(tmp_path: Path) -> None:
    if not _SINGLE_GATE:
        pytest.skip("this plugin needs lint and test, not a single gate")
    project = _project(tmp_path)
    _script(project, "bin/check")

    out = _ok(_resolve(project, _bin(tmp_path)))

    assert _source(out) == "script"
    assert _first(out, _GATE_ROLE) == "./bin/check"


def test_two_scripts_for_one_role_are_reported_and_nothing_is_guessed(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path)
    _script(project, "scripts/test.sh")
    _script(project, "tools/test")
    _script(project, "scripts/lint.sh")
    _default_bins(project)

    out = _ok_or_ask(_resolve(project, _bin(tmp_path)))
    found = _parsed(out)

    for role in {"lint", "test", _UNSCRIPTED}:
        assert role not in found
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

    found = _parsed(_ok_or_ask(_resolve(project, _bin(tmp_path))))

    assert "ask" in found
    assert _UNSCRIPTED not in found


def test_non_executable_and_unrelated_scripts_are_ignored(tmp_path: Path) -> None:
    project = _project(
        tmp_path, {"scripts/lint.sh": "#!/bin/sh\n", "scripts/deploy.sh": "x"}
    )
    _script(project, "scripts/release.sh")
    _default_bins(project)

    found = _parsed(_ok_or_ask(_resolve(project, _bin(tmp_path))))

    assert "ask" not in found
    assert _DEFAULTS_NOTE in found["note"]


def test_ci_steps_and_readme_commands_are_reported_but_defaults_still_print(
    tmp_path: Path,
) -> None:
    ci_one, ci_two, ci_three, doc_run = _CI_LINES
    workflow = (
        f"jobs:\n  check:\n    steps:\n      - name: Lint things\n        run: {ci_one}\n"
        f"      - uses: actions/checkout@v4\n      - run: |\n          {ci_two}\n"
        "          touch EXECUTED\n"
    )
    project = _project(
        tmp_path,
        {
            ".github/workflows/ci.yml": workflow,
            ".gitlab-ci.yml": f"lint:\n  script:\n    - {ci_three}\n",
            "README.md": "# App\n## Running the tests\nUse `make test` before a push.\n\n"
            f"    {doc_run}\n\n## License\nMIT, run `eslint` never.\n",
        },
    )
    _default_bins(project)

    out = _ok_or_ask(_resolve(project, _bin(tmp_path)))
    found = _parsed(out)
    candidates = "\n".join(found["candidate"])

    assert f"ci: .github/workflows/ci.yml: {ci_one}" in candidates
    assert f"ci: .github/workflows/ci.yml: {ci_two}" in candidates
    assert f"ci: .gitlab-ci.yml: {ci_three}" in candidates
    assert "doc: README.md under 'Running the tests': make test" in candidates
    assert f"doc: README.md under 'Running the tests': {doc_run}" in candidates
    assert "eslint never" not in candidates
    assert "actions/checkout" not in candidates
    if _IS_SHELL:
        # The shell plugins ask the owner instead of printing defaults next to candidates.
        assert "ask" in found
        assert _DEFAULTS_NOTE not in found.get("note", [])
    else:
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
    for role in _ROLES:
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
    marker = repo / ".claude" / "writing-posix-shell-gate.local"
    marker.parent.mkdir()
    marker.write_text("", encoding="utf-8")
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(f"#!/bin/sh\ncat <<'EOF'\n{printed}\nEOF\n", encoding="utf-8")
    resolver.chmod(0o755)
    event = {"session_id": "s"}
    env = {
        **{k: v for k, v in os.environ.items() if k != "PATH"},
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "WRITING_POSIX_SHELL_GATE_RESOLVER": str(resolver),
        "WRITING_POSIX_SHELL_TOUCH_STATE_DIR": str(tmp_path / "state"),
        "WRITING_POSIX_SHELL_HOOK_HOST": "claude",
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


_STOP_RUNS_RESOLVER = pytest.mark.skipif(
    _IS_SHELL,
    reason="the shell stop hook runs only the read-only static backstop, never a discovered gate",
)


def _failing_tool(bin_dir: Path, name: str) -> None:
    tool = bin_dir / name
    tool.write_text("#!/bin/sh\necho CHECK_FAILED\nexit 1\n", encoding="utf-8")
    tool.chmod(0o755)


@_STOP_RUNS_RESOLVER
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


@_STOP_RUNS_RESOLVER
def test_hook_is_silent_when_the_runner_executable_is_missing(tmp_path: Path) -> None:
    bin_dir = _bin(tmp_path)
    root = tmp_path / "repo"
    printed = f"root: {root}\nmanager: x\n{_ROLE}: no-such-runner-xyz {_ROLE}"

    assert _stop(tmp_path, printed, bin_dir=bin_dir).stdout == ""


@_STOP_RUNS_RESOLVER
def test_hook_is_silent_when_discovery_printed_only_candidates(tmp_path: Path) -> None:
    bin_dir = _bin(tmp_path)
    root = tmp_path / "repo"
    printed = (
        f"root: {root}\nmanager: x\nsource: none\ncandidate: ci: ci.yml: pytest\n"
        "ask: ask the owner"
    )

    assert _stop(tmp_path, printed, bin_dir=bin_dir).stdout == ""


@_STOP_RUNS_RESOLVER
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
    if _NEEDS_TYPECHECK or _IS_SHELL:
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
