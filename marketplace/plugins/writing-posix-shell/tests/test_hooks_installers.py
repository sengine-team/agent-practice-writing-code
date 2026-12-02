# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/hook_installer_tests.py.tmpl
# Regenerate with: just hooks
"""Smoke tests for the writing-posix-shell Codex and Grok hook installers.

Each test installs into a throwaway CODEX_HOME or Grok hooks directory, reruns the installer to
check it is idempotent, and uninstalls. HOME points into the temp directory so no run can touch
the real Codex or Grok configuration.
"""

from __future__ import annotations

import json
import os
import shlex
import stat
import subprocess
from pathlib import Path

import pytest
from conftest import PLUGIN_DIR

_CODEX_INSTALL = PLUGIN_DIR / "hooks" / "codex" / "install_codex_hooks.sh"
_GROK_INSTALL = PLUGIN_DIR / "hooks" / "grok" / "install_grok_hooks.sh"
_AGENT_NAMES = sorted(path.name for path in (PLUGIN_DIR / "agents").glob("*.toml"))
_GROK_TARGET = "writing-posix-shell-gate.json"
_BEGIN = "# writing-posix-shell gate begin"
_END = "# writing-posix-shell gate end"
_LEGACY_CONFIG = f'model = "kept"\n\n{_BEGIN}\n[[hooks.Stop]]\nmatcher = "*"\n{_END}\n'


def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return {**os.environ, "HOME": str(home), **extra}


def _codex(
    tmp_path: Path, codex_home: Path, *arguments: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(_CODEX_INSTALL), *arguments],
        capture_output=True,
        text=True,
        check=False,
        env=_env(tmp_path, CODEX_HOME=str(codex_home)),
    )


def _grok(
    tmp_path: Path, hooks_dir: Path, *arguments: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(_GROK_INSTALL), "--hooks-dir", str(hooks_dir), *arguments],
        capture_output=True,
        text=True,
        check=False,
        env=_env(tmp_path),
    )


def test_the_plugin_ships_codex_agents() -> None:
    assert _AGENT_NAMES


def test_codex_install_copies_agents_and_migrates_the_legacy_block(
    tmp_path: Path,
) -> None:
    codex_home = tmp_path / "codex-home"
    codex_home.mkdir()
    config = codex_home / "config.toml"
    config.write_text(_LEGACY_CONFIG, encoding="utf-8")

    result = _codex(tmp_path, codex_home)

    assert result.returncode == 0, result.stderr
    agents = codex_home / "agents"
    assert sorted(path.name for path in agents.iterdir()) == _AGENT_NAMES
    for name in _AGENT_NAMES:
        assert (agents / name).read_bytes() == (
            PLUGIN_DIR / "agents" / name
        ).read_bytes()
        assert stat.S_IMODE((agents / name).stat().st_mode) == 0o644
    text = config.read_text(encoding="utf-8")
    assert 'model = "kept"' in text
    assert _BEGIN not in text
    assert _END not in text


def test_codex_install_without_a_config_creates_no_config(tmp_path: Path) -> None:
    codex_home = tmp_path / "codex-home"

    result = _codex(tmp_path, codex_home)

    assert result.returncode == 0, result.stderr
    assert (
        sorted(path.name for path in (codex_home / "agents").iterdir()) == _AGENT_NAMES
    )
    assert not (codex_home / "config.toml").exists()


def test_codex_install_rerun_is_idempotent(tmp_path: Path) -> None:
    codex_home = tmp_path / "codex-home"
    codex_home.mkdir()
    (codex_home / "config.toml").write_text(_LEGACY_CONFIG, encoding="utf-8")
    assert _codex(tmp_path, codex_home).returncode == 0
    before = {
        path.name: path.read_bytes()
        for path in sorted((codex_home / "agents").iterdir())
    }
    config_before = (codex_home / "config.toml").read_bytes()

    second = _codex(tmp_path, codex_home)

    assert second.returncode == 0, second.stderr
    assert "already current" in second.stdout
    after = {
        path.name: path.read_bytes()
        for path in sorted((codex_home / "agents").iterdir())
    }
    assert after == before
    assert (codex_home / "config.toml").read_bytes() == config_before
    assert list((codex_home / "agents").glob(".*.tmp")) == []


def test_codex_uninstall_removes_only_the_shipped_agents(tmp_path: Path) -> None:
    codex_home = tmp_path / "codex-home"
    codex_home.mkdir()
    (codex_home / "config.toml").write_text('model = "kept"\n', encoding="utf-8")
    assert _codex(tmp_path, codex_home).returncode == 0
    unrelated = codex_home / "agents" / "someone-else.toml"
    unrelated.write_text("# unrelated\n", encoding="utf-8")

    result = _codex(tmp_path, codex_home, "--uninstall")

    assert result.returncode == 0, result.stderr
    assert sorted(path.name for path in (codex_home / "agents").iterdir()) == [
        "someone-else.toml"
    ]
    assert (
        (codex_home / "config.toml")
        .read_text(encoding="utf-8")
        .startswith('model = "kept"')
    )
    again = _codex(tmp_path, codex_home, "--uninstall")
    assert again.returncode == 0, again.stderr


def test_codex_rollback_restores_the_legacy_block_with_this_plugin_root(
    tmp_path: Path,
) -> None:
    codex_home = tmp_path / "codex-home"
    codex_home.mkdir()
    config = codex_home / "config.toml"
    config.write_text('model = "kept"\n', encoding="utf-8")

    result = _codex(tmp_path, codex_home, "--rollback")

    assert result.returncode == 0, result.stderr
    text = config.read_text(encoding="utf-8")
    assert _BEGIN in text
    assert str(PLUGIN_DIR) in text
    assert "__PLUGIN_ROOT__" not in text
    assert not (codex_home / "agents").exists()


def test_codex_rollback_and_uninstall_cannot_be_combined(tmp_path: Path) -> None:
    result = _codex(tmp_path, tmp_path / "codex-home", "--rollback", "--uninstall")

    assert result.returncode == 2
    assert not (tmp_path / "codex-home").exists()


def _commands(node: object) -> list[str]:
    """Every hook `command` string anywhere in a parsed hooks document."""
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "command" and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_commands(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_commands(item))
    return found


def test_grok_install_writes_a_valid_hook_file_beside_a_sibling(tmp_path: Path) -> None:
    hooks_dir = tmp_path / "hooks"
    hooks_dir.mkdir()
    sibling = hooks_dir / "peon-bridge.json"
    sibling.write_text('{"hooks":{}}\n', encoding="utf-8")

    result = _grok(tmp_path, hooks_dir)

    assert result.returncode == 0, result.stderr
    target = hooks_dir / _GROK_TARGET
    document: object = json.loads(target.read_text(encoding="utf-8"))
    commands = _commands(document)
    assert commands
    for command in commands:
        words = shlex.split(command)
        assert words[0] == "bash"
        assert words[1].startswith(str(PLUGIN_DIR))
        assert Path(words[1]).is_file(), words[1]
    assert sibling.read_text(encoding="utf-8") == '{"hooks":{}}\n'


def test_grok_install_rerun_is_idempotent(tmp_path: Path) -> None:
    hooks_dir = tmp_path / "hooks"
    assert _grok(tmp_path, hooks_dir).returncode == 0
    target = hooks_dir / _GROK_TARGET
    first = target.read_bytes()

    second = _grok(tmp_path, hooks_dir)

    assert second.returncode == 0, second.stderr
    assert target.read_bytes() == first
    assert [path.name for path in hooks_dir.iterdir()] == [_GROK_TARGET]


def test_grok_uninstall_removes_only_its_own_file(tmp_path: Path) -> None:
    hooks_dir = tmp_path / "hooks"
    hooks_dir.mkdir()
    sibling = hooks_dir / "peon-bridge.json"
    sibling.write_text('{"hooks":{}}\n', encoding="utf-8")
    assert _grok(tmp_path, hooks_dir).returncode == 0

    result = _grok(tmp_path, hooks_dir, "--uninstall")

    assert result.returncode == 0, result.stderr
    assert not (hooks_dir / _GROK_TARGET).exists()
    assert sibling.is_file()
    assert _grok(tmp_path, hooks_dir, "--uninstall").returncode == 0


def test_grok_install_defaults_to_grok_home_hooks(tmp_path: Path) -> None:
    grok_home = tmp_path / "grok-home"

    result = subprocess.run(
        ["bash", str(_GROK_INSTALL)],
        capture_output=True,
        text=True,
        check=False,
        env=_env(tmp_path, GROK_HOME=str(grok_home)),
    )

    assert result.returncode == 0, result.stderr
    assert (grok_home / "hooks" / _GROK_TARGET).is_file()
    assert not (tmp_path / "home" / ".grok").exists()


@pytest.mark.parametrize("installer", [_CODEX_INSTALL, _GROK_INSTALL])
def test_an_unknown_installer_argument_is_refused(
    tmp_path: Path, installer: Path
) -> None:
    result = subprocess.run(
        ["bash", str(installer), "--no-such-flag"],
        capture_output=True,
        text=True,
        check=False,
        env=_env(tmp_path, CODEX_HOME=str(tmp_path / "codex-home")),
    )

    assert result.returncode == 2
    assert "unknown arg" in result.stderr
