"""Run documented portable code and real interpreter-selecting harnesses."""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR
from test_corpus import CORPUS, TARGETS, controlled_environment, run_child
from test_resolve_gate import invoke, project, real_env
from test_shell_matrix import matrix_rows

if TYPE_CHECKING:
    from pathlib import Path

EXAMPLE = PLUGIN_DIR / "tests/fixtures/shellspec-project"


@pytest.mark.parametrize(
    "script",
    sorted([*CORPUS.glob("*/corrected.sh"), CORPUS / "enumeration/print-paths.sh"]),
    ids=lambda path: path.parent.name,
)
def test_corrected_corpus_passes_real_static_tools(script: Path) -> None:
    for argv in (
        ["dash", "-n", str(script)],
        ["busybox", "ash", "-n", str(script)],
        ["shfmt", "-ln", "posix", "-d", str(script)],
        ["shellcheck", "--shell=sh", "--source-path=SCRIPTDIR", "-x", str(script)],
    ):
        result = subprocess.run(
            argv,
            env=controlled_environment(),
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
        assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("target", TARGETS, ids=("dash", "busybox-ash"))
def test_documented_pipeline_checks_each_stage(
    tmp_path: Path, target: tuple[str, ...]
) -> None:
    text = (PLUGIN_DIR / "skills/writing-posix-shell/posix-errors.md").read_text()
    examples = re.findall(r"```sh\n(.*?)```", text, re.DOTALL)
    assert len(examples) == 1
    script = tmp_path / "pipeline.sh"
    script.write_text(examples[0])
    for argv in (
        [*target, "-n", str(script)],
        ["shfmt", "-ln", "posix", "-d", str(script)],
        ["shellcheck", "--shell=sh", str(script)],
    ):
        checked = subprocess.run(
            argv,
            env=controlled_environment(),
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
        assert checked.returncode == 0, checked.stdout + checked.stderr
    source = tmp_path / "two words"
    source.write_text("old\n")
    output = tmp_path / "published"
    good = run_child(script, tmp_path, target, str(source), str(output))
    assert (good.returncode, good.stdout, good.stderr) == (0, "", "")
    assert output.read_text() == "new\n"
    assert output.stat().st_mode & 0o777 == 0o644
    output.unlink()
    bad = run_child(script, tmp_path, target, "missing", str(output))
    assert bad.returncode != 0
    assert not output.exists()
    assert not list(tmp_path.glob(".checked-pipeline.*"))
    absent = run_child(script, tmp_path, target)
    assert absent.returncode == 64
    assert "usage:" in absent.stderr


def example_project(tmp_path: Path) -> Path:
    root = project(tmp_path)
    shutil.copytree(EXAMPLE, root, dirs_exist_ok=True)
    return root


def test_real_default_shellspec_matrix_and_observed_identity(tmp_path: Path) -> None:
    root = example_project(tmp_path)
    result = invoke(root, "--full", env=real_env())
    assert result.returncode == 0, result.stdout + result.stderr
    rows = matrix_rows(result.stdout)
    assert [(row["target"], row["argv"], row["status"]) for row in rows] == [
        ("dash", ["dash"], 0),
        ("busybox-ash", ["busybox", "ash"], 0),
    ]
    assert all("--shell" in str(row["recipe"]) for row in rows)
    assert sorted((root / "observed").read_text().splitlines()) == [
        "busybox-ash",
        "dash",
    ]


@pytest.mark.parametrize("target", ["dash", "busybox-ash"])
def test_real_bats_selects_posix_child(tmp_path: Path, target: str) -> None:
    root = example_project(tmp_path)
    result = subprocess.run(
        ["bats", "test/child.bats"],
        cwd=root,
        env=controlled_environment({"TARGET_SHELL": target, "EXPECTED_TARGET": target}),
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"observed {target}" in result.stdout
    assert (root / "observed").read_text().strip() == target


def test_bats_miswired_target_fails_identity_check(tmp_path: Path) -> None:
    root = example_project(tmp_path)
    result = subprocess.run(
        ["bats", "test/child.bats"],
        cwd=root,
        env=controlled_environment(
            {"TARGET_SHELL": "dash", "EXPECTED_TARGET": "busybox-ash"}
        ),
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 1


def test_harness_versions_are_real() -> None:
    for name in ("shellspec", "bats", "busybox", "shfmt", "shellcheck"):
        executable = shutil.which(name, path=controlled_environment()["PATH"])
        assert executable, f"INCOMPLETE: missing {name}"
        result = subprocess.run(
            [executable, *([] if name == "busybox" else ["--version"])],
            env=controlled_environment(),
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
        assert result.returncode == 0
        assert result.stdout.strip()


def test_bats_harness_uses_bats_aware_static_checks() -> None:
    script = str(EXAMPLE / "test/child.bats")
    for argv in (
        ["shfmt", "-ln", "bats", "-d", script],
        ["shellcheck", "--shell=bats", script],
    ):
        result = subprocess.run(
            argv,
            env=controlled_environment(),
            text=True,
            capture_output=True,
            check=False,
            timeout=10,
        )
        assert result.returncode == 0, result.stdout + result.stderr
