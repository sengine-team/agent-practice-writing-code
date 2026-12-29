"""Behavioral coverage must select each actual interpreter."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import PLUGIN_DIR
from posix_targets import ShellTarget, resolve_shells
from shell_config import ShellConfig
from test_resolve_gate import GOOD, fake_env, invoke, project, real_env, records


def matrix_rows(output: str) -> list[dict[str, object]]:
    return [
        json.loads(line.removeprefix("matrix: "))
        for line in output.splitlines()
        if line.startswith("matrix: ")
    ]


def matrix_project(
    tmp_path: Path, *, miswire: bool = False, partial: bool = False
) -> Path:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD)
    (root / "harness.py").write_text(
        (PLUGIN_DIR / "tests/fixtures/matrix/harness.py").read_text()
    )
    recipes = (PLUGIN_DIR / "tests/fixtures/matrix/shell-conventions.toml").read_text()
    if miswire:
        recipes = recipes.replace("--target-shell=busybox-ash", "--target-shell=dash")
    if partial:
        recipes = "\n".join(
            line
            for line in recipes.splitlines()
            if not line.startswith("busybox-ash =")
        )
    (root / "shell-conventions.toml").write_text(recipes)
    return root


def test_target_resolution() -> None:
    assert resolve_shells(ShellConfig()) == (
        ShellTarget("dash", ("dash",)),
        ShellTarget("busybox-ash", ("busybox", "ash")),
    )
    targets = resolve_shells(
        ShellConfig(posix_shells=("dash", "busybox-ash", "bash-posix"))
    )
    assert targets[-1].argv == ("bash", "--posix")


@pytest.mark.parametrize(
    "targets", [("unknown",), ("bash-posix",), ("dash", "bash-posix")]
)
def test_unknown_or_supplementary_only_is_incomplete(targets: tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match=r"unknown POSIX|required POSIX"):
        resolve_shells(ShellConfig(posix_shells=targets))


def test_real_per_target_harness(tmp_path: Path) -> None:
    root = matrix_project(tmp_path)
    result = invoke(root, "--full", env=real_env())
    assert result.returncode == 0, result.stdout + result.stderr
    rows = matrix_rows(result.stdout)
    assert [(row["target"], row["argv"], row["status"]) for row in rows] == [
        ("dash", ["dash"], 0),
        ("busybox-ash", ["busybox", "ash"], 0),
    ]
    assert all("--target-shell=" in str(row["recipe"]) for row in rows)
    assert "observed interpreter: dash" in result.stdout
    assert "observed interpreter: busybox-ash" in result.stdout


def test_miswired_harness_fails_observation(tmp_path: Path) -> None:
    root = matrix_project(tmp_path, miswire=True)
    result = invoke(root, "--full", env=real_env())
    assert result.returncode == 1, result.stdout + result.stderr
    assert [row["status"] for row in matrix_rows(result.stdout)] == [0, 1]


def test_partial_recipes_incomplete(tmp_path: Path) -> None:
    root = matrix_project(tmp_path, partial=True)
    result = invoke(root, "--full", env=real_env())
    assert result.returncode == 2, result.stdout + result.stderr
    assert [row["status"] for row in matrix_rows(result.stdout)] == [0, 2]


def test_opaque_test_runs_once_and_cannot_cover_matrix(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD)
    (root / "hardcoded.py").write_text(
        'import subprocess\nsubprocess.run(["/bin/sh", "-c", "true"], check=True)\nwith open("count", "a") as f: f.write("x")\n'
    )
    (root / "shell-conventions.toml").write_text(
        '[posix.gate]\ntest="python3 hardcoded.py"\n'
    )
    for count in ("x", "xx"):
        result = invoke(root, "--full", env=real_env())
        assert result.returncode == 2, result.stdout + result.stderr
        assert (root / "count").read_text() == count
        assert all(row["status"] == 2 for row in matrix_rows(result.stdout))


def test_no_behavioral_cases_is_incomplete(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD)
    result = invoke(root, "--full", env=real_env())
    assert result.returncode == 2, result.stdout + result.stderr


def test_2024_probes_trusted_constants_and_tools(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD + "touch NEVER\n")
    (root / "shell-conventions.toml").write_text('[posix]\nstandard="2024"\n')
    env, log = fake_env(tmp_path)
    result = invoke(root, "--run", "ok.sh", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    calls = records(log)
    probes = [
        call
        for call in calls
        if call[0] in {"dash", "busybox"}
        and isinstance(call[1], list)
        and "-c" in call[1]
    ]
    assert len(probes) == 2
    assert all("pipefail" in str(call) for call in probes)
    assert all("NEVER" not in str(call) for call in probes)
    assert not (root / "NEVER").exists()


@pytest.mark.parametrize("fail", ["dash", "busybox", "shellcheck", "shfmt"])
def test_2024_missing_capability_is_incomplete(tmp_path: Path, fail: str) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD)
    (root / "shell-conventions.toml").write_text('[posix]\nstandard="2024"\n')
    env, _ = fake_env(tmp_path, fail=fail)
    assert invoke(root, "--run", "ok.sh", env=env).returncode == 2


def test_real_2024_tooling_unsupported(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD)
    (root / "shell-conventions.toml").write_text('[posix]\nstandard="2024"\n')
    result = invoke(root, "--run", "ok.sh", env=real_env())
    assert result.returncode == 2
    assert "2024" in result.stdout
    assert "capability" in result.stdout or "tooling" in result.stdout


def test_2017_never_probes_pipefail(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD)
    env, log = fake_env(tmp_path)
    assert invoke(root, "--run", "ok.sh", env=env).returncode == 0
    for shell, argv in records(log):
        if shell in ("dash", "busybox"):
            assert isinstance(argv, list)
            assert "-c" not in argv


def test_default_shellspec_selects_actual_shells(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD)
    spec = root / "spec"
    spec.mkdir()
    (root / ".shellspec").write_text("")
    (spec / "runtime_spec.sh").write_text(
        'Describe "interpreter selection"\n  identify() { readlink "/proc/$$/exe" >> observed; }\n  It "executes in the selected interpreter"\n    When call identify\n    The status should be success\n  End\nEnd\n'
    )
    (root / "shell-conventions.toml").write_text(
        '[files]\n"spec/runtime_spec.sh"="ignore"\n'
    )
    result = invoke(root, "--full", env=real_env())
    assert result.returncode == 0, result.stdout + result.stderr
    assert [row["status"] for row in matrix_rows(result.stdout)] == [0, 0]
    observed = (root / "observed").read_text().splitlines()
    assert len(observed) == 2
    assert Path(observed[0]).name == "dash"
    assert Path(observed[1]).name == "busybox"


def test_empty_shellspec_examples_incomplete(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD)
    (root / "spec").mkdir()
    (root / ".shellspec").write_text("")
    (root / "spec/empty_spec.sh").write_text('Describe "empty"\nEnd\n')
    (root / "shell-conventions.toml").write_text(
        '[files]\n"spec/empty_spec.sh"="ignore"\n'
    )
    assert invoke(root, "--full", env=real_env()).returncode == 2


def test_2024_tool_probe_ignores_diagnostic_suppression(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD)
    (root / ".shellcheckrc").write_text("disable=SC3003,SC3040\n")
    (root / "shell-conventions.toml").write_text('[posix]\nstandard="2024"\n')
    result = invoke(root, "--run", "ok.sh", env=real_env())
    assert result.returncode == 2
    assert "tooling unsupported" in result.stdout
