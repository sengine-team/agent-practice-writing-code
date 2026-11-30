"""Tests for static shell-file classification and Git discovery."""

from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING

import pytest
from shell_support import Classification, classify_file, discover_files, load_config

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / ".nobackup").touch()
    return tmp_path


def _write(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("relative", "content", "expected_dialect", "expected_reason"),
    [
        ("script", "#!/usr/bin/env bash\necho hi\n", "bash", "shebang"),
        ("script", "#!/usr/bin/env -S bash -eu\necho hi\n", "bash", "shebang"),
        ("script", "#!/bin/sh\necho hi\n", "posix", "shebang"),
        ("script", "#!/usr/bin/env dash\necho hi\n", "posix", "shebang"),
        ("lib.bash", "printf '%s\\n' hi\n", "bash", "suffix"),
        ("suite.bats", "@test 'works' { :; }\n", "bats", "suffix"),
        (
            "library",
            "# shellcheck shell=bash\nprintf '%s\\n' hi\n",
            "bash",
            "directive",
        ),
        ("script.sh", "printf '%s\\n' hi\n", "unknown", "ambiguous"),
        ("script", "#!/usr/bin/env zsh\necho hi\n", "other", "unsupported"),
    ],
)
def test_classify_static_evidence(
    project: Path,
    relative: str,
    content: str,
    expected_dialect: str,
    expected_reason: str,
) -> None:
    path = _write(project, relative, content)

    result = classify_file(project, path, load_config(project))

    assert result.dialect == expected_dialect
    assert expected_reason in result.reason
    assert result.path == relative


def test_explicit_configuration_wins_and_libraries_are_classified(
    project: Path,
) -> None:
    _write(
        project,
        "shell-conventions.toml",
        """
[files]
"script.sh" = "posix"

[bash]
libraries = ["lib/no-extension"]
""".lstrip(),
    )
    configured = _write(project, "script.sh", "#!/usr/bin/env bash\n")
    library = _write(project, "lib/no-extension", "printf '%s\\n' hi\n")
    config = load_config(project)

    assert classify_file(project, configured, config) == Classification(
        path="script.sh", dialect="posix", reason="configured files entry"
    )
    library_result = classify_file(project, library, config)
    assert library_result.dialect == "bash"
    assert "configured Bash library" in library_result.reason


def test_conflicting_shebang_and_shellcheck_directive_is_unresolved(
    project: Path,
) -> None:
    path = _write(
        project,
        "script",
        "#!/usr/bin/env bash\n# shellcheck shell=sh\nprintf '%s\\n' hi\n",
    )

    result = classify_file(project, path, load_config(project))

    assert result.dialect == "unknown"
    assert "conflicting" in result.reason


def test_symlink_keeps_its_lexical_identity_for_explicit_configuration(
    project: Path,
) -> None:
    _write(project, "shell-conventions.toml", '[files]\n"alias.sh" = "posix"\n')
    target = _write(project, "target.bash", "#!/usr/bin/env bash\n")
    alias = project / "alias.sh"
    alias.symlink_to(target)

    result = classify_file(project, alias, load_config(project))

    assert result == Classification(
        path="alias.sh", dialect="posix", reason="configured files entry"
    )


def test_library_declaration_must_agree_with_static_evidence(project: Path) -> None:
    _write(project, "shell-conventions.toml", '[bash]\nlibraries = ["library"]\n')
    library = _write(project, "library", "#!/bin/sh\n")

    result = classify_file(project, library, load_config(project))

    assert result.dialect == "unknown"
    assert "library declaration conflicts" in result.reason


def test_library_declaration_preserves_conflicting_static_evidence(
    project: Path,
) -> None:
    _write(project, "shell-conventions.toml", '[bash]\nlibraries = ["library"]\n')
    library = _write(
        project,
        "library",
        "#!/usr/bin/env bash\n# shellcheck shell=sh\n",
    )

    result = classify_file(project, library, load_config(project))

    assert result.dialect == "unknown"
    assert result.reason == "conflicting shebang and ShellCheck directive"


@pytest.mark.parametrize(
    "config_text",
    [
        "[bash]\nlibraries = ['library']\n[posix]\nlibraries = ['library']\n",
        "[files]\n'library' = 'posix'\n[bash]\nlibraries = ['library']\n",
    ],
)
def test_conflicting_library_declarations_are_rejected(
    project: Path, config_text: str
) -> None:
    _write(project, "shell-conventions.toml", config_text)

    with pytest.raises(ValueError, match="library"):
        load_config(project)


@pytest.mark.parametrize(
    "config_text",
    [
        "[files]\n'../escape' = 'bash'\n",
        "[files]\n'script' = 'invalid'\n",
        "[bash]\nunknown = true\n",
        "[strict_overrides.'script']\nrequired_options = ['e', 'e']\nreason = 'duplicate'\n",
        "[strict_overrides.'script']\nrequired_options = ['e']\nreason = ''\n",
        "[posix.tests]\ndash = ''\n",
        "[files]\n'posix-script' = 'posix'\n[strict_overrides.'posix-script']\nrequired_options = ['pipefail']\nreason = 'invalid'\n",
        "[files]\n'suite' = 'bats'\n[strict_overrides.'suite']\nrequired_options = []\nreason = 'invalid'\n",
        "[files]\n'ignored' = 'ignore'\n[strict_overrides.'ignored']\nrequired_options = []\nreason = 'invalid'\n",
        "[bash]\nlibraries = ['library']\n[strict_overrides.'library']\nrequired_options = []\nreason = 'invalid'\n",
    ],
)
def test_invalid_configuration_is_rejected(project: Path, config_text: str) -> None:
    _write(project, "shell-conventions.toml", config_text)

    with pytest.raises(
        ValueError,
        match=r"(exact root-relative|one of|unsupported|duplicate|nonempty|invalid|library|POSIX|Bats|ignored)",
    ):
        load_config(project)


def test_strict_overrides_and_posix_test_recipes_are_typed(project: Path) -> None:
    _write(
        project,
        "shell-conventions.toml",
        """
[bash]
minimum_version = "5.2"
libraries = ["lib.bash"]

[bash.gate]
lint = "shellcheck script.bash"

[posix]
standard = "2017"
shells = ["dash", "busybox-ash"]
libraries = ["lib.sh"]

[posix.tests]
dash = "./test --target-shell=dash"

[strict_overrides."scripts/legacy.bash"]
required_options = ["e", "u"]
reason = "legacy command semantics"
""".lstrip(),
    )
    _write(project, "scripts/legacy.bash", "#!/usr/bin/env bash\n")

    config = load_config(project)

    assert config.bash_minimum_version == "5.2"
    assert config.bash_libraries == ("lib.bash",)
    assert config.bash_gate.lint == "shellcheck script.bash"
    assert config.posix_standard == "2017"
    assert config.posix_shells == ("dash", "busybox-ash")
    assert config.posix_tests == (("dash", "./test --target-shell=dash"),)
    assert config.strict_overrides[0].path == "scripts/legacy.bash"
    assert config.strict_overrides[0].required_options == ("e", "u")


def test_ancestor_configuration_uses_git_root_relative_paths(project: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    _write(project, "shell-conventions.toml", '[files]\n"scripts/tool.sh" = "posix"\n')
    scripts = project / "scripts"
    script = _write(scripts, "tool.sh", "#!/usr/bin/env bash\n")

    result = classify_file(scripts, script, load_config(scripts))

    assert result == Classification(
        path="scripts/tool.sh", dialect="posix", reason="configured files entry"
    )


def test_deleted_and_root_escaping_paths_are_not_classified(project: Path) -> None:
    deleted = project / "gone.bash"
    escaped_target = project.parent / "outside.bash"
    escaped_target.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    escaped = project / "escaped.bash"
    escaped.symlink_to(escaped_target)

    deleted_result = classify_file(project, deleted, load_config(project))
    escaped_result = classify_file(project, escaped, load_config(project))

    assert deleted_result.dialect == "other"
    assert "does not exist" in deleted_result.reason
    assert escaped_result.dialect == "other"
    assert "escapes root" in escaped_result.reason


def test_classification_never_executes_a_candidate(project: Path) -> None:
    marker = project / "executed"
    candidate = _write(
        project,
        "candidate.bash",
        f"#!/usr/bin/env bash\ntouch {marker!s}\n",
    )
    candidate.chmod(0o755)

    result = classify_file(project, candidate, load_config(project))

    assert result.dialect == "bash"
    assert not marker.exists()


def test_non_utf8_filename_is_preserved_without_decoding_failure(project: Path) -> None:
    name = os.fsdecode(b"bad-\xff.bash")
    path = project / name
    path.write_text("#!/usr/bin/env bash\n", encoding="utf-8")

    result = classify_file(project, path, load_config(project))

    assert result.dialect == "bash"
    assert result.path == name


def test_discover_files_uses_git_candidates_and_preserves_unusual_names(
    project: Path,
) -> None:
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    _write(project, ".gitignore", "vendor/\nignored.bash\n")
    tracked = _write(project, "tracked.bash", "#!/usr/bin/env bash\n")
    strange = _write(project, "new\nline.bash", "#!/usr/bin/env bash\n")
    option_like = _write(project, "-option.bash", "#!/usr/bin/env bash\n")
    _write(project, "vendor/ignored.bash", "#!/usr/bin/env bash\n")
    _write(project, "ignored.bash", "#!/usr/bin/env bash\n")
    subprocess.run(
        ["git", "add", ".gitignore", "tracked.bash"], cwd=project, check=True
    )

    found = discover_files(project)

    assert set(found) == {tracked, strange, option_like}


def test_discover_files_uses_nearest_configuration_from_supplied_directory(
    project: Path,
) -> None:
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    scripts = project / "scripts"
    _write(
        scripts, "shell-conventions.toml", '[files]\n"scripts/tool.bash" = "ignore"\n'
    )
    _write(scripts, "tool.bash", "#!/usr/bin/env bash\n")

    assert discover_files(scripts) == []


def test_discover_files_returns_nothing_for_a_non_git_root(project: Path) -> None:
    _write(project, "script.bash", "#!/usr/bin/env bash\n")

    assert discover_files(project) == []
