"""Runnable documentation is parsed, checked, and exercised as a child."""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR
from test_corpus import CORPUS, controlled_environment, run_child

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    "script", sorted(CORPUS.glob("*/corrected.bash")), ids=lambda path: path.parent.name
)
def test_corrected_corpus_passes_real_static_tools(script: Path) -> None:
    shellcheck = shutil.which("shellcheck")
    assert shellcheck, "INCOMPLETE: ShellCheck is missing"
    for argv in (
        ["bash", "-n", str(script)],
        ["shfmt", "-d", str(script)],
        [shellcheck, "-x", "--shell=bash", "--source-path=SCRIPTDIR", str(script)],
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


@pytest.mark.parametrize("case", ["conditional", "substitution"])
def test_default_shellcheck_does_not_prove_error_propagation(case: str) -> None:
    shellcheck = shutil.which("shellcheck")
    assert shellcheck, "INCOMPLETE: ShellCheck is missing"
    result = subprocess.run(
        [shellcheck, "--shell=bash", str(CORPUS / case / "faulty.bash")],
        env=controlled_environment(),
        text=True,
        capture_output=True,
        check=False,
        timeout=10,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_documented_snapshot_handles_copy_failure(tmp_path: Path) -> None:
    reference = PLUGIN_DIR / "skills/writing-bash/bash-errors.md"
    examples = re.findall(r"```bash\n(.*?)```", reference.read_text(), re.DOTALL)
    assert len(examples) == 1
    script = tmp_path / "snapshot.bash"
    script.write_text(examples[0])
    env = controlled_environment()
    shellcheck = shutil.which("shellcheck")
    assert shellcheck, "INCOMPLETE: ShellCheck is missing"
    for argv in (
        ["bash", "-n", str(script)],
        ["shfmt", "-d", str(script)],
        [shellcheck, "--shell=bash", str(script)],
    ):
        result = subprocess.run(
            argv, env=env, text=True, capture_output=True, check=False, timeout=10
        )
        assert result.returncode == 0, result.stdout + result.stderr
    source = tmp_path / "two words"
    source.write_text("snapshot\n")
    target = tmp_path / "published"
    good = run_child(script, tmp_path, str(source), str(target))
    assert (good.returncode, good.stdout, good.stderr) == (0, "copied\n", "")
    assert target.read_text() == "snapshot\n"
    target.unlink()
    bad = run_child(script, tmp_path, "missing", str(target))
    assert bad.returncode == 1
    assert bad.stdout == ""
    assert "cannot stat" in bad.stderr
    assert not target.exists()
    absent = run_child(script, tmp_path)
    assert (absent.returncode, absent.stdout, absent.stderr) == (
        64,
        "",
        "usage: snapshot INPUT OUTPUT\n",
    )
