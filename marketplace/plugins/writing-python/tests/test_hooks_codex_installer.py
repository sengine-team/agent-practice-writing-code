"""Tests for Codex hook installer config migration, rollback and agent sync."""

from __future__ import annotations

import hashlib
import os
import shlex
import shutil
import stat
import subprocess
import tomllib
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

_INSTALL = PLUGIN_DIR / "hooks" / "codex" / "install_codex_hooks.sh"


BEGIN = "# writing-python gate begin"
END = "# writing-python gate end"


def _rendered_legacy_block() -> str:
    template = (PLUGIN_DIR / "hooks" / "codex" / "managed_block.toml").read_text(
        encoding="utf-8"
    )
    return template.replace("__PLUGIN_ROOT__", str(PLUGIN_DIR))


def _append_block(text: str, block: str) -> str:
    separator = (
        ""
        if not text or text.endswith("\n\n")
        else ("\n" if text.endswith("\n") else "\n\n")
    )
    return f"{text}{separator}{block}"


def _run_installer(config: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "bash",
            str(_INSTALL),
            "--plugin-root",
            str(PLUGIN_DIR),
            "--config",
            str(config),
            *arguments,
        ],
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )


@pytest.mark.parametrize("mode", [(), ("--uninstall",)])
def test_migration_absent_file_does_not_create_config(
    tmp_path: Path, mode: tuple[str, ...]
) -> None:
    config = tmp_path / "missing-parent" / "config.toml"
    result = _run_installer(config, *mode, "--agents-dir", str(tmp_path / "agents"))
    assert result.returncode == 0
    assert not config.exists()
    assert not config.parent.exists()


def test_rollback_absent_file_creates_exact_legacy_block(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    result = _run_installer(config, "--rollback")
    assert result.returncode == 0
    assert config.read_text(encoding="utf-8") == _rendered_legacy_block()


def test_installer_escapes_unusual_plugin_root(tmp_path: Path) -> None:
    unusual_root = tmp_path / 'plugin "quoted"\nline-🧪'
    unusual_root.mkdir()
    config = tmp_path / "config.toml"
    result = subprocess.run(
        [
            "bash",
            str(_INSTALL),
            "--plugin-root",
            str(unusual_root),
            "--config",
            str(config),
            "--rollback",
        ],
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )
    assert result.returncode == 0
    tomllib.loads(config.read_text(encoding="utf-8"))


# The five plain metacharacter fragments plus one complete command
# substitution payload -- the same list the Grok installer tests use.
_SHELL_METACHARACTER_FRAGMENTS = [
    'has "double" quotes and a space',
    "has 'single' quotes",
    "has a $DOLLAR token",
    "has a $(touch INJECTED) substitution",
    "has a `touch INJECTED` backtick",
    "has a \\ backslash",
]


@pytest.mark.parametrize("fragment", _SHELL_METACHARACTER_FRAGMENTS)
def test_installer_command_is_shell_safe_for_metacharacter_roots(
    tmp_path: Path, fragment: str
) -> None:
    """The legacy config block's command must survive any plugin root a
    filesystem permits: shlex-splitting it must yield exactly
    ["bash", <script path>], for both the PostToolUse and Stop entries.
    """
    plugin_root = tmp_path / fragment
    plugin_root.mkdir()
    config = tmp_path / "config.toml"

    result = subprocess.run(
        [
            "bash",
            str(_INSTALL),
            "--plugin-root",
            str(plugin_root),
            "--config",
            str(config),
            "--rollback",
        ],
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )

    assert result.returncode == 0, result.stderr
    data = tomllib.loads(config.read_text(encoding="utf-8"))
    for hook_name, script in (
        ("PostToolUse", "codex_post_edit.sh"),
        ("Stop", "codex_coarse_typecheck.sh"),
    ):
        command = data["hooks"][hook_name][0]["hooks"][0]["command"]
        assert shlex.split(command) == [
            "bash",
            f"{plugin_root}/hooks/common/{script}",
        ]


@pytest.mark.parametrize("fragment", _SHELL_METACHARACTER_FRAGMENTS)
def test_installer_command_does_not_execute_shell_metacharacters_in_plugin_root(
    tmp_path: Path, fragment: str
) -> None:
    """A plugin root is attacker-influenced. The legacy config block's
    command must never be able to run a shell command via the installed
    PostToolUse or Stop entries. shlex.split (the sibling test above) is
    only a Python approximation of shell word splitting; running the
    installed command through bash -c is what actually proves safety.
    """
    marker = tmp_path / "INJECTED"
    plugin_root = tmp_path / fragment
    plugin_root.mkdir()
    config = tmp_path / "config.toml"

    result = subprocess.run(
        [
            "bash",
            str(_INSTALL),
            "--plugin-root",
            str(plugin_root),
            "--config",
            str(config),
            "--rollback",
        ],
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )
    assert result.returncode == 0, result.stderr

    data = tomllib.loads(config.read_text(encoding="utf-8"))
    for hook_name in ("PostToolUse", "Stop"):
        command = data["hooks"][hook_name][0]["hooks"][0]["command"]
        subprocess.run(
            ["bash", "-c", command], capture_output=True, text=True, cwd=tmp_path
        )
        assert not marker.exists(), f"{hook_name} command executed injected shell code"


def _state_text(state: str) -> str | None:
    block = _rendered_legacy_block()
    states = {
        "absent-file": None,
        "absent-block": 'model = "x"\n',
        "valid-block": f'model = "x"\n{block}theme = "dark"\n',
        "duplicate-begin": f"{BEGIN}\n{BEGIN}\n{END}\n",
        "duplicate-end": f"{BEGIN}\n{END}\n{END}\n",
        "begin-only": f"{BEGIN}\n",
        "end-only": f"{END}\n",
        "reversed": f"{END}\n{BEGIN}\n",
        "marker-like": f'note = "{BEGIN} and {END}"\n# prefix {BEGIN}\n',
    }
    return states[state]


@pytest.mark.parametrize("mode", ["normal", "uninstall", "rollback"])
@pytest.mark.parametrize(
    "state",
    [
        "absent-file",
        "absent-block",
        "valid-block",
        "duplicate-begin",
        "duplicate-end",
        "begin-only",
        "end-only",
        "reversed",
        "marker-like",
    ],
)
def test_migration_state_matrix(tmp_path: Path, mode: str, state: str) -> None:
    config = tmp_path / "config.toml"
    before_text = _state_text(state)
    if before_text is not None:
        config.write_text(before_text, encoding="utf-8")
        config.chmod(0o640)
    arguments = {
        "normal": (),
        "uninstall": ("--uninstall",),
        "rollback": ("--rollback",),
    }[mode]

    result = _run_installer(config, *arguments)

    invalid = state in {
        "duplicate-begin",
        "duplicate-end",
        "begin-only",
        "end-only",
        "reversed",
    }
    if invalid:
        assert result.returncode != 0
        assert config.read_text(encoding="utf-8") == before_text
        assert stat.S_IMODE(config.stat().st_mode) == 0o640
        assert list(config.parent.glob(f".{config.name}.*.tmp")) == []
        return
    assert result.returncode == 0
    if mode != "rollback":
        if state == "absent-file":
            assert not config.exists()
        elif state == "valid-block":
            assert config.read_text(encoding="utf-8") == (
                'model = "x"\ntheme = "dark"\n'
            )
        else:
            assert config.read_text(encoding="utf-8") == before_text
    elif state == "absent-file":
        assert config.read_text(encoding="utf-8") == _rendered_legacy_block()
    elif state in {"absent-block", "marker-like"}:
        assert config.read_text(encoding="utf-8") == _append_block(
            before_text or "", _rendered_legacy_block()
        )
    else:
        assert config.read_text(encoding="utf-8") == (
            'model = "x"\n' + _rendered_legacy_block() + 'theme = "dark"\n'
        )
    if before_text is not None:
        assert stat.S_IMODE(config.stat().st_mode) == 0o640


@pytest.mark.parametrize("mode", [(), ("--uninstall",), ("--rollback",)])
def test_migration_preserves_crlf_outside_exact_markers(
    tmp_path: Path, mode: tuple[str, ...]
) -> None:
    config = tmp_path / "config.toml"
    block = _rendered_legacy_block().replace("\n", "\r\n")
    before = f'model = "x"\r\n{block}theme = "dark"\r\n'.encode()
    config.write_bytes(before)
    config.chmod(0o640)

    result = _run_installer(config, *mode)

    assert result.returncode == 0
    if mode == ("--rollback",):
        expected = (
            b'model = "x"\r\n'
            + _rendered_legacy_block().encode()
            + b'theme = "dark"\r\n'
        )
    else:
        expected = b'model = "x"\r\ntheme = "dark"\r\n'
    assert config.read_bytes() == expected
    assert stat.S_IMODE(config.stat().st_mode) == 0o640


@pytest.mark.parametrize(
    ("before", "separator"),
    [
        ("", ""),
        ('model = "x"', "\n\n"),
        ('model = "x"\n', "\n"),
        ('model = "x"\n\n', ""),
    ],
)
def test_rollback_appends_only_required_newlines(
    tmp_path: Path, before: str, separator: str
) -> None:
    config = tmp_path / "config.toml"
    config.write_text(before, encoding="utf-8")

    result = _run_installer(config, "--rollback")

    assert result.returncode == 0
    assert config.read_text(encoding="utf-8") == (
        before + separator + _rendered_legacy_block()
    )


@pytest.mark.parametrize(
    ("before", "separator"),
    [
        (b'model = "x"\r\n', b"\n"),
        (b'model = "x"\r\n\r\n', b""),
        (b'model = "x"\n\r\n', b""),
    ],
)
def test_rollback_counts_crlf_as_one_logical_line_ending(
    tmp_path: Path, before: bytes, separator: bytes
) -> None:
    config = tmp_path / "config.toml"
    config.write_bytes(before)

    result = _run_installer(config, "--rollback")

    assert result.returncode == 0
    assert config.read_bytes() == (
        before + separator + _rendered_legacy_block().encode("utf-8")
    )


@pytest.mark.parametrize("mode", [(), ("--uninstall",), ("--rollback",)])
@pytest.mark.parametrize("dangling", [False, True])
def test_migration_rejects_symlink_config_without_mutation(
    tmp_path: Path, mode: tuple[str, ...], dangling: bool
) -> None:
    target = tmp_path / "target.toml"
    target_bytes = b'model = "target"\n'
    if not dangling:
        target.write_bytes(target_bytes)
        target.chmod(0o640)
    config = tmp_path / "config.toml"
    config.symlink_to(target)
    link_target = config.readlink()

    result = _run_installer(config, *mode)

    assert result.returncode != 0
    assert config.is_symlink()
    assert config.readlink() == link_target
    if dangling:
        assert not target.exists()
    else:
        assert target.read_bytes() == target_bytes
        assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert list(config.parent.glob(f".{config.name}.*.tmp")) == []


@pytest.mark.parametrize(
    "arguments",
    [
        ("--config", "--rollback"),
        ("--config",),
        ("--plugin-root", "--rollback"),
        ("--plugin-root",),
        ("--rollback", "--uninstall"),
        ("--uninstall", "--rollback"),
        ("--rollback", "--rollback", "--uninstall"),
        ("--uninstall", "--uninstall", "--rollback"),
        ("--unknown",),
    ],
)
def test_migration_rejects_invalid_arguments_without_writing(
    tmp_path: Path, arguments: tuple[str, ...]
) -> None:
    config = tmp_path / "config.toml"
    before = b'model = "unchanged"\n'
    config.write_bytes(before)
    config.chmod(0o640)

    result = _run_installer(config, *arguments)

    assert result.returncode != 0
    assert config.read_bytes() == before
    assert stat.S_IMODE(config.stat().st_mode) == 0o640
    assert list(config.parent.glob(f".{config.name}.*.tmp")) == []


@pytest.mark.parametrize(
    "arguments",
    [
        ("--config", "--rollback"),
        ("--config",),
        ("--plugin-root", "--rollback"),
        ("--plugin-root",),
        ("--rollback", "--uninstall"),
        ("--uninstall", "--rollback"),
        ("--rollback", "--rollback", "--uninstall"),
        ("--uninstall", "--uninstall", "--rollback"),
        ("--unknown",),
    ],
)
def test_migration_argument_errors_do_not_create_parent(
    tmp_path: Path, arguments: tuple[str, ...]
) -> None:
    config = tmp_path / "missing-parent" / "config.toml"

    result = _run_installer(config, *arguments)

    assert result.returncode != 0
    assert not config.parent.exists()


@pytest.mark.parametrize("mode", [(), ("--uninstall",), ("--rollback",)])
@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\x85"])
def test_migration_does_not_treat_unicode_separator_as_line_ending(
    tmp_path: Path, mode: tuple[str, ...], separator: str
) -> None:
    config = tmp_path / "config.toml"
    before = (
        f"# marker-like{separator}{BEGIN}\n# marker-like{separator}{END}\n"
    ).encode()
    config.write_bytes(before)

    result = _run_installer(config, *mode)

    assert result.returncode == 0
    expected = (
        before
        if mode != ("--rollback",)
        else before + b"\n" + _rendered_legacy_block().encode("utf-8")
    )
    assert config.read_bytes() == expected


def _multiline_marker_text(kind: str, newline: str) -> str:
    delimiters = {
        "basic": ('note = """', '"""'),
        "basic-escaped": ('note = """', '"""'),
        "literal": ("note = '''", "'''"),
    }
    opening, closing = delimiters[kind]
    lines = [opening, "inside"]
    if kind == "basic-escaped":
        lines.append('escaped delimiter: \\"""')
    lines.extend([BEGIN, END, closing])
    return newline.join(lines) + newline


@pytest.mark.parametrize("mode", ["normal", "uninstall", "rollback"])
@pytest.mark.parametrize("real_block", [False, True])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("kind", ["basic", "basic-escaped", "literal"])
def test_migration_ignores_exact_markers_inside_multiline_strings(
    tmp_path: Path,
    mode: str,
    real_block: bool,
    newline: str,
    kind: str,
) -> None:
    config = tmp_path / "config.toml"
    string_text = _multiline_marker_text(kind, newline)
    block = _rendered_legacy_block().replace("\n", newline)
    before = (string_text + (block if real_block else "")).encode()
    config.write_bytes(before)
    config.chmod(0o640)
    arguments = {
        "normal": (),
        "uninstall": ("--uninstall",),
        "rollback": ("--rollback",),
    }[mode]

    result = _run_installer(config, *arguments)

    assert result.returncode == 0, result.stderr
    if mode != "rollback":
        expected = string_text.encode()
    elif real_block:
        expected = string_text.encode() + _rendered_legacy_block().encode()
    else:
        expected = string_text.encode() + b"\n" + _rendered_legacy_block().encode()
    assert config.read_bytes() == expected
    assert stat.S_IMODE(config.stat().st_mode) == 0o640


@pytest.mark.parametrize("mode", [(), ("--uninstall",), ("--rollback",)])
def test_migration_rejects_unclosed_multiline_string_without_writing(
    tmp_path: Path, mode: tuple[str, ...]
) -> None:
    config = tmp_path / "config.toml"
    before = f'note = """\n{BEGIN}\n{END}\n'.encode()
    config.write_bytes(before)
    config.chmod(0o640)

    result = _run_installer(config, *mode)

    assert result.returncode != 0
    assert config.read_bytes() == before
    assert stat.S_IMODE(config.stat().st_mode) == 0o640
    assert list(config.parent.glob(f".{config.name}.*.tmp")) == []


def test_codex_installer_help_prints_the_usage_block_without_the_generated_header() -> (
    None
):
    """--help must show the usage block, and neither the header nor code.

    The rendered file carries three do-not-edit header lines the template
    does not, so the `sed` help window is expressed in rendered line
    numbers. A header change that does not shift it silently truncates
    --help, which is exactly what happened when the header was introduced.
    """
    result = subprocess.run(
        ["bash", str(_INSTALL), "--help"], capture_output=True, text=True
    )

    assert result.returncode == 0, result.stderr
    assert "GENERATED FILE" not in result.stdout
    assert "Regenerate with: just hooks" not in result.stdout
    assert "set -euo pipefail" not in result.stdout
    assert result.stdout.startswith(
        "# install_codex_hooks.sh — install the Codex agents and remove the legacy hook block"
    )
    assert result.stdout.rstrip("\n").endswith("# trusted in the Codex TUI (/hooks).")


_AGENT_NAMES = ("python-implementer.toml", "python-reviewer.toml")


def _agent_plugin_root(tmp_path: Path, *, hashes: str | None = None) -> Path:
    """A plugin root holding the shipped agent TOMLs, as the Codex build stages it."""
    root = tmp_path / "plugin"
    (root / "agents").mkdir(parents=True)
    for name in _AGENT_NAMES:
        shutil.copy(PLUGIN_DIR / "agents" / name, root / "agents" / name)
    shutil.copy(
        PLUGIN_DIR / "agents" / "python-implementer.md",
        root / "agents" / "python-implementer.md",
    )
    if hashes is not None:
        (root / "agents" / "agent-hashes.txt").write_text(hashes, encoding="utf-8")
    return root


def _run_agent_installer(
    plugin_root: Path, codex_home: Path, *arguments: str
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["CODEX_HOME"] = str(codex_home)
    return subprocess.run(
        ["bash", str(_INSTALL), "--plugin-root", str(plugin_root), *arguments],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def test_installer_copies_agent_tomls_into_codex_home_agents(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"

    result = _run_agent_installer(root, codex_home)

    assert result.returncode == 0, result.stderr
    agents = codex_home / "agents"
    assert sorted(path.name for path in agents.iterdir()) == list(_AGENT_NAMES)
    for name in _AGENT_NAMES:
        assert (agents / name).read_bytes() == (root / "agents" / name).read_bytes()
        assert stat.S_IMODE((agents / name).stat().st_mode) == 0o644
    assert not (codex_home / "config.toml").exists()


def test_installer_agents_dir_defaults_beside_the_config(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    config = tmp_path / "elsewhere" / "config.toml"

    result = _run_agent_installer(
        root, tmp_path / "unused-home", "--config", str(config)
    )

    assert result.returncode == 0, result.stderr
    assert sorted(p.name for p in (config.parent / "agents").iterdir()) == list(
        _AGENT_NAMES
    )
    assert not (tmp_path / "unused-home").exists()


def test_installer_agent_install_is_idempotent(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"
    _run_agent_installer(root, codex_home)
    target = codex_home / "agents" / "python-reviewer.toml"
    target.chmod(0o600)

    result = _run_agent_installer(root, codex_home)

    assert result.returncode == 0, result.stderr
    assert "already current" in result.stdout
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert list((codex_home / "agents").glob(".*.tmp")) == []


def test_installer_refreshes_an_older_shipped_agent(tmp_path: Path) -> None:
    old = b'name = "python-reviewer"\n# an older shipped version\n'
    old_digest = hashlib.sha256(old).hexdigest()
    root = _agent_plugin_root(tmp_path, hashes=f"{old_digest}  python-reviewer.toml\n")
    codex_home = tmp_path / "codex-home"
    target = codex_home / "agents" / "python-reviewer.toml"
    target.parent.mkdir(parents=True)
    target.write_bytes(old)
    target.chmod(0o640)

    result = _run_agent_installer(root, codex_home)

    assert result.returncode == 0, result.stderr
    assert f"updated Codex agent {target}" in result.stdout
    assert target.read_bytes() == (root / "agents" / target.name).read_bytes()
    assert stat.S_IMODE(target.stat().st_mode) == 0o640


def test_installer_keeps_an_edited_agent_and_fails(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"
    target = codex_home / "agents" / "python-implementer.toml"
    target.parent.mkdir(parents=True)
    edited = b'name = "python-implementer"\n# my own edit\n'
    target.write_bytes(edited)

    result = _run_agent_installer(root, codex_home)

    assert result.returncode == 1
    assert target.read_bytes() == edited
    assert f"kept {target}" in result.stderr
    assert "Move it aside" in result.stderr
    # The other agent is still installed.
    assert (codex_home / "agents" / "python-reviewer.toml").is_file()


def test_installer_never_writes_through_an_agent_symlink(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"
    elsewhere = tmp_path / "elsewhere.toml"
    elsewhere.write_bytes(b"# not ours\n")
    target = codex_home / "agents" / "python-reviewer.toml"
    target.parent.mkdir(parents=True)
    target.symlink_to(elsewhere)

    for arguments in ((), ("--uninstall",)):
        result = _run_agent_installer(root, codex_home, *arguments)
        assert f"kept {target}" in result.stderr
        assert target.is_symlink()
        assert elsewhere.read_bytes() == b"# not ours\n"


def test_uninstall_removes_shipped_agents_and_keeps_edited_ones(
    tmp_path: Path,
) -> None:
    old = b"# an older shipped reviewer\n"
    root = _agent_plugin_root(
        tmp_path,
        hashes=f"{hashlib.sha256(old).hexdigest()}  python-reviewer.toml\n",
    )
    codex_home = tmp_path / "codex-home"
    agents = codex_home / "agents"
    agents.mkdir(parents=True)
    (agents / "python-reviewer.toml").write_bytes(old)
    (agents / "python-implementer.toml").write_bytes(b"# my own edit\n")
    (agents / "someone-else.toml").write_bytes(b"# unrelated\n")

    result = _run_agent_installer(root, codex_home, "--uninstall")

    assert result.returncode == 0, result.stderr
    assert sorted(p.name for p in agents.iterdir()) == [
        "python-implementer.toml",
        "someone-else.toml",
    ]
    assert "Delete it yourself" in result.stderr


def test_uninstall_without_installed_agents_creates_nothing(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"

    result = _run_agent_installer(root, codex_home, "--uninstall")

    assert result.returncode == 0, result.stderr
    assert not codex_home.exists()


def test_rollback_leaves_agents_alone(tmp_path: Path) -> None:
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"

    result = _run_agent_installer(root, codex_home, "--rollback")

    assert result.returncode == 0, result.stderr
    assert (codex_home / "config.toml").is_file()
    assert not (codex_home / "agents").exists()


def test_config_error_stops_before_any_agent_is_written(tmp_path: Path) -> None:
    """An invalid legacy config stops the run before any agent is written."""
    root = _agent_plugin_root(tmp_path)
    codex_home = tmp_path / "codex-home"
    codex_home.mkdir()
    (codex_home / "config.toml").write_text(f"{BEGIN}\n", encoding="utf-8")

    result = _run_agent_installer(root, codex_home)

    assert result.returncode != 0
    assert not (codex_home / "agents").exists()
