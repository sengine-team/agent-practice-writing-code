"""Test POSIX ownership using the shared static shell classifier."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from shell_support import (
    Classification,
    ShellConfig,
    classify_file,
    discover_files,
    load_config,
)

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / ".nobackup").touch()
    return tmp_path


def _write(root: Path, relative: str, content: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("relative", "content", "dialect", "reason"),
    [
        ("script", "#!/bin/sh\n", "posix", "shebang"),
        ("script", "#!/usr/bin/env sh\n", "posix", "shebang"),
        ("script", "#!/usr/bin/env -S dash -eu\n", "posix", "shebang"),
        ("script", "#!/bin/ash\n", "posix", "shebang"),
        ("lib.sh", "# shellcheck shell=sh\n", "posix", "directive"),
        ("script", "#!/usr/bin/env bash\n", "bash", "shebang"),
        ("lib.bash", ":\n", "bash", "suffix"),
        ("script", "#!/bin/zsh\n", "other", "unsupported"),
        (
            "suite.bats",
            "@test 'portable child' { run /bin/sh script; }\n",
            "bats",
            "suffix",
        ),
        (
            "suite.bats",
            "#!/usr/bin/env bats\n@test 'portable child' { run /bin/sh script; }\n",
            "bats",
            "shebang",
        ),
        ("unknown.sh", ":\n", "unknown", "ambiguous"),
    ],
)
def test_static_evidence_routes_posix_and_excludes_siblings(
    project: Path, relative: str, content: str, dialect: str, reason: str
) -> None:
    path = _write(project, relative, content)

    result = classify_file(project, path, load_config(project))

    assert result.path == relative
    assert result.dialect == dialect
    assert reason in result.reason


def test_posix_configuration_and_libraries_use_shared_interfaces(project: Path) -> None:
    _write(
        project,
        "shell-conventions.toml",
        '[files]\n"declared.sh" = "posix"\n'
        '[posix]\nstandard = "2017"\nshells = ["dash", "busybox-ash"]\n'
        'libraries = ["lib/no-extension"]\n'
        '[posix.gate]\nsyntax = "custom syntax"\nformat = "custom format"\n'
        'lint = "custom lint"\ntest = "custom test"\n'
        '[posix.tests]\ndash = "custom test --target-shell=dash"\n'
        '[strict_overrides."legacy.sh"]\nrequired_options = ["u"]\n'
        'reason = "explicit status handling"\n',
    )
    declared = _write(project, "declared.sh", "#!/usr/bin/env bash\n")
    library = _write(project, "lib/no-extension", ":\n")
    _write(project, "legacy.sh", "#!/bin/sh\n")

    config = load_config(project)

    assert isinstance(config, ShellConfig)
    assert classify_file(project, declared, config) == Classification(
        "declared.sh", "posix", "configured files entry"
    )
    assert classify_file(project, library, config).dialect == "posix"
    assert config.posix_libraries == ("lib/no-extension",)
    assert config.posix_standard == "2017"
    assert config.posix_shells == ("dash", "busybox-ash")
    assert config.posix_gate.syntax == "custom syntax"
    assert config.posix_gate.format == "custom format"
    assert config.posix_gate.lint == "custom lint"
    assert config.posix_gate.test == "custom test"
    assert config.posix_tests == (("dash", "custom test --target-shell=dash"),)
    assert config.strict_overrides[0].required_options == ("u",)
    assert config.strict_overrides[0].reason == "explicit status handling"


def test_posix_library_conflicting_with_bash_is_unresolved(project: Path) -> None:
    _write(project, "shell-conventions.toml", '[posix]\nlibraries = ["library"]\n')
    library = _write(project, "library", "#!/usr/bin/env bash\n")

    result = classify_file(project, library, load_config(project))

    assert result.dialect == "unknown"
    assert "library declaration conflicts" in result.reason


def test_classification_never_executes_or_sources_candidate(project: Path) -> None:
    path = _write(project, "script", "#!/bin/sh\ntouch executed\n")
    path.chmod(0o755)

    assert classify_file(project, path, load_config(project)).dialect == "posix"
    assert not (project / "executed").exists()


def test_discovery_preserves_mixed_dialects_for_caller_routing(project: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    _write(project, ".gitignore", "ignored.sh\n")
    _write(project, "shell-conventions.toml", '[posix]\nlibraries = ["lib"]\n')
    _write(project, "lib", ":\n")
    _write(project, "portable\nscript", "#!/bin/sh\n")
    _write(project, "sibling.bash", "#!/usr/bin/env bash\n")
    _write(project, "suite.bats", "@test 'child' { run /bin/sh script; }\n")
    _write(project, "unknown.sh", ":\n")
    _write(project, "ignored.sh", "#!/bin/sh\n")
    _write(project, "zsh-script", "#!/bin/zsh\n")
    subprocess.run(["git", "add", ".gitignore", "lib"], cwd=project, check=True)
    config = load_config(project)

    routed = {
        path.name: classify_file(project, path, config).dialect
        for path in discover_files(project)
    }

    assert routed == {
        "lib": "posix",
        "portable\nscript": "posix",
        "sibling.bash": "bash",
        "suite.bats": "bats",
        "unknown.sh": "unknown",
    }
