"""Portable strict policy and explicit, exact-path deviations."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from posix_static import strict_policy
from shell_config import ShellConfig, StrictOverride
from test_resolve_gate import GOOD, invoke, project, real_env

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    "header",
    [
        "set -eu",
        "set -e\nset -u",
        "set -o errexit\nset -o nounset",
        "# comment\nset -eu",
    ],
)
def test_2017_headers(header: str) -> None:
    assert (
        strict_policy(
            "#!/bin/sh\n" + header + "\nprintf ok\n", "ok.sh", ShellConfig()
        ).status
        == 0
    )


@pytest.mark.parametrize(
    "body",
    [
        "# set -eu\nprintf ok",
        "printf 'set -eu'",
        "if true; then set -eu; fi",
        "printf ok\nset -eu",
        "set -e # ; set -u",
        "set -eu; set +e",
        "set ${OPTIONS}",
    ],
)
def test_fake_late_conditional_or_dynamic(body: str) -> None:
    assert strict_policy("#!/bin/sh\n" + body, "ok.sh", ShellConfig()).status != 0


def test_shebang_and_overrides() -> None:
    assert strict_policy("set -eu\n", "ok.sh", ShellConfig()).status == 1
    config = ShellConfig(
        strict_overrides=(StrictOverride("legacy.sh", ("u",), "expected failures"),)
    )
    result = strict_policy("#!/bin/sh\nset -u\n", "legacy.sh", config)
    assert result.status == 0
    assert "expected failures" in result.message
    assert strict_policy("#!/bin/sh\nset -u\n", "other.sh", config).status == 1


@pytest.mark.parametrize(
    "entry",
    [
        'required_options=["pipefail"]\nreason="x"',
        'required_options=["e","e"]\nreason="x"',
        'required_options=["bad"]\nreason="x"',
        'required_options=[]\nreason=""',
    ],
)
def test_invalid_overrides(tmp_path: Path, entry: str) -> None:
    root = project(tmp_path)
    (root / "ok.sh").write_text(GOOD)
    (root / "shell-conventions.toml").write_text('[strict_overrides."ok.sh"]\n' + entry)
    assert invoke(root, "--run", "ok.sh").returncode == 2


@pytest.mark.parametrize(
    "target", ["library.sh", "harness.bats", "unknown.sh", "missing.sh", "ignored.sh"]
)
def test_override_requires_executable(tmp_path: Path, target: str) -> None:
    root = project(tmp_path)
    (root / "library.sh").write_text("helper() { :; }\n")
    (root / "harness.bats").write_text('@test "ok" { true; }\n')
    (root / "unknown.sh").write_text(":\n")
    (root / "ignored.sh").write_text(GOOD)
    (root / "shell-conventions.toml").write_text(
        '[posix]\nlibraries=["library.sh"]\n[files]\n"ignored.sh"="ignore"\n[strict_overrides."'
        + target
        + '"]\nrequired_options=[]\nreason="legacy"\n'
    )
    assert invoke(root, "--run").returncode == 2


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ("if true; then set +e; fi\n", 1),
        ("helper() { set +e; }\n", 0),
        ("helper() { set +e; }\nhelper\n", 2),
        ('"set" +e\n', 1),
        ("command eval 'set +e'\n", 2),
    ],
)
def test_library_preserves_caller(tmp_path: Path, body: str, status: int) -> None:
    root = project(tmp_path)
    (root / "lib.sh").write_text(body)
    (root / "shell-conventions.toml").write_text('[posix]\nlibraries=["lib.sh"]\n')
    result = invoke(root, "--run", "lib.sh", env=real_env())
    assert result.returncode == status, result.stdout + result.stderr


def test_override_reported_static_and_full_without_losing_checks(
    tmp_path: Path,
) -> None:
    from test_resolve_gate import fake_env, records
    from test_shell_matrix import matrix_project

    root = matrix_project(tmp_path)
    (root / "ok.sh").write_text('#!/bin/sh\nprintf "%s\\n" legacy\n')
    config = root / "shell-conventions.toml"
    config.write_text(
        config.read_text()
        + '[strict_overrides."ok.sh"]\nrequired_options=[]\nreason="legacy explicit status checks"\n'
    )
    env, log = fake_env(tmp_path)
    result = invoke(root, "--run", "ok.sh", env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert {call[0] for call in records(log)} >= {
        "dash",
        "busybox",
        "shfmt",
        "shellcheck",
    }
    assert "required options []" in result.stdout
    assert "legacy explicit status checks" in result.stdout
    result = invoke(root, "--full", env=real_env())
    assert result.returncode == 0, result.stdout + result.stderr
    assert "legacy explicit status checks" in result.stdout
    assert '"status": 0' in result.stdout
