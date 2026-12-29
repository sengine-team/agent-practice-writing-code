"""Conservative strict-header policy and exact-path exemptions."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from bash_static import strict_policy
from shell_config import ShellConfig, StrictOverride

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    "header",
    [
        "set -euo pipefail",
        "set -e\nset -u\nset -o pipefail",
        "# comment\nset -eu\nset -o pipefail",
    ],
)
def test_strict_prefix_accepted(header: str) -> None:
    assert (
        strict_policy(
            "#!/usr/bin/env bash\n" + header + "\nprintf ok\n", "ok.bash", ShellConfig()
        ).status
        == 0
    )


@pytest.mark.parametrize(
    "body",
    [
        "# set -euo pipefail\nprintf ok",
        "printf 'set -euo pipefail'",
        "if true; then set -euo pipefail; fi",
        "printf ok\nset -euo pipefail",
        "set -eu\nprintf ok",
        "set -euo pipefail; set +e\nprintf ok",
    ],
)
def test_fake_conditional_late_or_disabled_settings_fail(body: str) -> None:
    assert strict_policy("#!/bin/bash\n" + body, "ok.bash", ShellConfig()).status != 0


def test_unsupported_header_is_incomplete() -> None:
    assert (
        strict_policy(
            "#!/bin/bash\nset ${OPTIONS}\nprintf ok\n", "ok.bash", ShellConfig()
        ).status
        == 2
    )


def test_shebang_required() -> None:
    assert (
        strict_policy("set -euo pipefail\nprintf ok\n", "ok.bash", ShellConfig()).status
        == 1
    )


def test_exact_override_replaces_required_options() -> None:
    config = ShellConfig(
        strict_overrides=(
            StrictOverride("ok.bash", ("u",), "expected pipeline failure"),
        )
    )
    result = strict_policy("#!/bin/bash\nset -u\nprintf ok\n", "ok.bash", config)
    assert result.status == 0
    assert all(
        word in result.message for word in ("ok.bash", "u", "expected pipeline failure")
    )
    assert (
        strict_policy("#!/bin/bash\nset -u\nprintf ok\n", "other.bash", config).status
        == 1
    )


def test_libraries_preserve_options() -> None:
    config = ShellConfig(bash_libraries=("lib.bash",))
    assert strict_policy("library() { printf ok; }\n", "lib.bash", config).status == 0
    assert strict_policy("set -eu\n", "lib.bash", config).status == 1


def test_override_does_not_disable_lint_format_or_tests(tmp_path: Path) -> None:
    from test_resolve_gate import fake_env, invoke, project, records

    root = project(tmp_path)
    (root / "legacy.bash").write_text("#!/bin/bash\nprintf ok\n")
    (root / "shell-conventions.toml").write_text(
        '[strict_overrides."legacy.bash"]\nrequired_options=[]\nreason="legacy error semantics"\n[bash.gate]\ntest="printf tested > result"\n'
    )
    env, log = fake_env(tmp_path)
    result = invoke(root, "--run", "legacy.bash", env=env)
    assert result.returncode == 0, result.stdout
    assert {call[0] for call in records(log)} >= {"bash", "shfmt", "shellcheck"}
    assert "legacy error semantics" in result.stdout
    result = invoke(root, "--full")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (root / "result").read_text() == "tested"


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ("if true; then set +e; fi\n", 1),
        ("helper() { set +e; }\n", 0),
        ("helper() { set +e; }\nhelper\n", 2),
        ('"set" +e\n', 1),
    ],
)
def test_real_library_source_time_options(
    tmp_path: Path, body: str, status: int
) -> None:
    import os

    from test_resolve_gate import TOOLS, invoke, project

    root = project(tmp_path)
    (root / "lib.bash").write_text(body)
    (root / "shell-conventions.toml").write_text('[bash]\nlibraries=["lib.bash"]\n')
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", "lib.bash", env=env)
    assert result.returncode == status, result.stdout + result.stderr


@pytest.mark.parametrize(
    "config",
    [
        '[strict_overrides."file.bash"]\nrequired_options=["unknown"]\nreason="x"\n',
        '[strict_overrides."*.bash"]\nrequired_options=[]\nreason="x"\n',
        '[strict_overrides."../file.bash"]\nrequired_options=[]\nreason="x"\n',
        '[strict_overrides]\nrequired_options=[]\nreason="global"\n',
    ],
)
def test_invalid_override_forms_are_rejected(tmp_path: Path, config: str) -> None:
    from test_resolve_gate import invoke, project

    root = project(tmp_path)
    (root / "file.bash").write_text("#!/bin/bash\nset -euo pipefail\n")
    (root / "shell-conventions.toml").write_text(config)
    assert invoke(root, "--run", "file.bash").returncode == 2


@pytest.mark.parametrize(
    ("header", "status"),
    [
        ("set -e # ; set -u; set -o pipefail", 1),
        ("set -euo pipefail # 'quoted comment'; ignored", 0),
        ("set -e '# ; set -u; set -o pipefail'", 2),
        ("set -euo pipefail#not-a-comment", 2),
    ],
)
def test_header_comments_do_not_supply_options(header: str, status: int) -> None:
    result = strict_policy(
        "#!/bin/bash\n" + header + "\nprintf ok\n", "ok.bash", ShellConfig()
    )
    assert result.status == status


def test_real_header_comment_cannot_supply_strict_options(tmp_path: Path) -> None:
    import os

    from test_resolve_gate import TOOLS, invoke, project

    root = project(tmp_path)
    (root / "comment.bash").write_text(
        "#!/bin/bash\nset -e # ; set -u; set -o pipefail\nprintf ok\n"
    )
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", "comment.bash", env=env)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "missing ['pipefail', 'u']" in result.stdout


@pytest.mark.parametrize(
    "body",
    [
        "builtin eval 'set +e'\n",
        "command source ./other.bash\n",
        "builtin . ./other.bash\n",
        "command builtin eval 'set +e'\n",
    ],
)
def test_real_wrapped_dynamic_library_calls_are_incomplete(
    tmp_path: Path, body: str
) -> None:
    import os

    from test_resolve_gate import TOOLS, invoke, project

    root = project(tmp_path)
    (root / "lib.bash").write_text(body)
    (root / "other.bash").write_text("set +e\n")
    (root / "shell-conventions.toml").write_text('[bash]\nlibraries=["lib.bash"]\n')
    env = {**os.environ, "PATH": f"{TOOLS}:{os.environ['PATH']}"}
    result = invoke(root, "--run", "lib.bash", env=env)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "library caller-option check status 2" in result.stdout
