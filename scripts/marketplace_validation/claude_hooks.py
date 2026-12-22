"""Claude Code ``hooks/hooks.json`` checks for staged plugins."""

from __future__ import annotations

import os
import shlex
from typing import TYPE_CHECKING

from .common import read_json
from .hook_commands import resolve_hook_command_reference

if TYPE_CHECKING:
    from pathlib import Path

    from .common import JsonValue

PLUGIN_ROOT_VAR = "${CLAUDE_PLUGIN_ROOT}"
_INTERPRETERS: frozenset[str] = frozenset({"bash", "sh", "python3", "python", "node"})


def validate_claude_hooks(plugin_root: Path, errors: list[str]) -> None:
    """Check ``hooks/hooks.json``: well-formed, and every plugin script it runs exists.

    A script run directly (no interpreter in front) must also be executable.
    A plugin with no hooks.json has nothing to check.
    """
    config = plugin_root / "hooks" / "hooks.json"
    if not config.exists():
        return
    payload = read_json(config, errors)
    if payload is None:
        return
    hooks = payload.get("hooks")
    if not isinstance(hooks, dict) or not hooks:
        errors.append(f"{config} hooks must be a non-empty object")
        return
    for event, groups in hooks.items():
        where = f"{config} hooks.{event}"
        if not isinstance(groups, list) or not groups:
            errors.append(f"{where} must be a non-empty list")
            continue
        for group in groups:
            _validate_group(group, where, plugin_root, errors)


def _validate_group(
    group: JsonValue, where: str, plugin_root: Path, errors: list[str]
) -> None:
    if not isinstance(group, dict):
        errors.append(f"{where} group must be an object")
        return
    handlers = group.get("hooks")
    if not isinstance(handlers, list) or not handlers:
        errors.append(f"{where} must have at least one handler")
        return
    for handler in handlers:
        if not isinstance(handler, dict):
            errors.append(f"{where} handler must be an object")
            continue
        command = handler.get("command")
        if (
            handler.get("type") != "command"
            or not isinstance(command, str)
            or not command.strip()
        ):
            errors.append(f"{where} handler must carry a command")
            continue
        _validate_command(command, where, plugin_root, errors)


def _split_command(command: str) -> list[str] | None:
    try:
        return shlex.split(command)
    except ValueError:
        return None


def _is_env_assignment(token: str) -> bool:
    name, sep, _ = token.partition("=")
    return bool(sep) and name.isidentifier()


def _validate_command(
    command: str, where: str, plugin_root: Path, errors: list[str]
) -> None:
    tokens = _split_command(command)
    if tokens is None:
        errors.append(f"{where} command is not valid shell syntax: {command}")
        return
    # Leading VAR=value words are skipped; they are not part of the program.
    while tokens and _is_env_assignment(tokens[0]):
        tokens.pop(0)
    if not tokens:
        errors.append(f"{where} handler must carry a command")
        return
    direct = tokens[0] not in _INTERPRETERS
    script = (
        tokens[0]
        if direct
        else next((t for t in tokens[1:] if not t.startswith("-")), None)
    )
    if script is None or not script.startswith(PLUGIN_ROOT_VAR):
        return
    path = resolve_hook_command_reference(script, plugin_root)
    if not path.is_relative_to(plugin_root.resolve()):
        errors.append(f"{where} command must reference a file inside the plugin")
    elif not path.is_file():
        errors.append(
            f"{where} command references a file that does not exist: {script}"
        )
    elif direct and not os.access(path, os.X_OK):
        errors.append(f"{where} command runs a file that is not executable: {script}")
