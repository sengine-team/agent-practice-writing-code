"""Checks on one handler of the shared gate-hook convention and the adapter it runs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .hook_commands import hook_command_file_reference

if TYPE_CHECKING:
    from .common import JsonObject


@dataclass(frozen=True)
class HandlerLocation:
    """Where a handler sits: the config file, plugin and event it is declared for."""

    config_path: Path
    plugin_name: str
    event: str

    @property
    def where(self) -> str:
        return f"{self.config_path} {self.plugin_name} hooks.{self.event}"


@dataclass(frozen=True)
class HandlerExpectation:
    """What the handler must say: its command and timeout, and where its adapter lives."""

    expected_command: str | None
    expected_timeout: int
    required_dir: str | None = None
    required_prefix: str | None = None


def _handler_command(
    handler: JsonObject, where: str, expected_command: str | None, errors: list[str]
) -> str | None:
    """Check the handler's field set and command; return the command when it is a string."""
    if set(handler) != {"type", "command", "timeout"}:
        errors.append(f"{where} handler fields are invalid")
    command = handler.get("command")
    if not (handler.get("type") == "command" and isinstance(command, str)):
        errors.append(f"{where} command is invalid")
        return None
    if expected_command is not None and command != expected_command:
        errors.append(f"{where} command is invalid")
    return command


def _timeout_is_valid(handler: JsonObject, expected_timeout: int) -> bool:
    timeout_value = handler.get("timeout")
    return (
        isinstance(timeout_value, int)
        and not isinstance(timeout_value, bool)
        and timeout_value == expected_timeout
    )


def _validate_adapter(
    command: str,
    where: str,
    plugin_root: Path,
    errors: list[str],
    expectation: HandlerExpectation,
) -> None:
    token = hook_command_file_reference(command)
    if token is None or not token.startswith("${CLAUDE_PLUGIN_ROOT}"):
        errors.append(f"{where} command must reference a plugin-root file")
        return
    rel = token[len("${CLAUDE_PLUGIN_ROOT}") :].lstrip("/")
    adapter = (plugin_root / rel).resolve(strict=False)
    try:
        adapter.relative_to(plugin_root.resolve())
    except ValueError:
        errors.append(f"{where} adapter escapes plugin")
        return
    required_dir = expectation.required_dir
    if required_dir is not None and str(Path(rel).parent) != required_dir:
        errors.append(f"{where} adapter must live under {required_dir}")
    required_prefix = expectation.required_prefix
    if required_prefix is not None and not Path(rel).name.startswith(required_prefix):
        errors.append(f"{where} adapter name must start with {required_prefix}")
    if not adapter.is_file() or adapter.stat().st_mode & 0o111 == 0:
        errors.append(f"{where} adapter is not executable")


def validate_codex_gate_handler(
    group: JsonObject,
    plugin_root: Path,
    location: HandlerLocation,
    expectation: HandlerExpectation,
    errors: list[str],
) -> None:
    where = location.where
    handlers = group.get("hooks")
    if (
        not isinstance(handlers, list)
        or len(handlers) != 1
        or not isinstance(handlers[0], dict)
    ):
        errors.append(f"{where} must have one handler")
        return
    handler = handlers[0]
    command = _handler_command(handler, where, expectation.expected_command, errors)
    if not _timeout_is_valid(handler, expectation.expected_timeout):
        errors.append(f"{where} timeout is invalid")
    if command is not None:
        _validate_adapter(command, where, plugin_root, errors, expectation)
