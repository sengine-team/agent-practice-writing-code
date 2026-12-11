"""Tests for Codex hook installer config migration, rollback and shell safety."""

from __future__ import annotations

import os
import shlex
import stat
import subprocess
import tomllib
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

_INSTALL = PLUGIN_DIR / "hooks" / "codex" / "install_codex_hooks.sh"


BEGIN = "# writing-rust gate begin"
END = "# writing-rust gate end"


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
        ("Stop", "codex_coarse_check.sh"),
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
