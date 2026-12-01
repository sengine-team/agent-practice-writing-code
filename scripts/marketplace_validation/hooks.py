"""Codex hook manifest checks for staged plugins.

The pinned payloads live in hook_pins.py, the command-file checks in hook_commands.py and the
strict gate-hook shape in gate_hook_shape.py.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .common import expect, read_json
from .gate_hook_shape import validate_codex_gate_hook_shape
from .hook_commands import is_plausible_hook_matcher, validate_codex_hook_command_target
from .hook_pins import (
    CODEX_RECOGNIZED_HOOK_EVENTS,
    GATE_HOOK_EVENTS,
    PINNED_CODEX_HOOKS,
    validate_pinned_codex_hooks,
)

if TYPE_CHECKING:
    from pathlib import Path

    from .common import JsonObject


def validate_codex_hooks(
    manifest: JsonObject,
    manifest_path: Path,
    plugin_root: Path,
    errors: list[str],
) -> None:
    if "hooks" not in manifest:
        if plugin_root.name == "writing-python":
            errors.append(f"{manifest_path} {plugin_root.name} hooks is required")
        return
    value = manifest.get("hooks")
    if not isinstance(value, str) or not value.startswith("./"):
        errors.append(f"{manifest_path} hooks must be one ./-relative path")
        return
    target = (plugin_root / value[2:]).resolve(strict=False)
    try:
        target.relative_to(plugin_root.resolve())
    except ValueError:
        errors.append(f"{manifest_path} hooks escapes plugin root")
        return
    if not target.is_file():
        errors.append(f"{manifest_path} hooks must reference a file")
        return
    payload = read_json(target, errors)
    if payload is None:
        return
    _validate_codex_hook_payload(
        payload, target, plugin_root, plugin_name=plugin_root.name, errors=errors
    )


def _validate_hook_handler(
    handler: object, where: str, plugin_root: Path, errors: list[str]
) -> None:
    if not isinstance(handler, dict):
        errors.append(f"{where} handler must be an object")
        return
    command = handler.get("command")
    if (
        handler.get("type") != "command"
        or not isinstance(command, str)
        or not command.strip()
    ):
        errors.append(f"{where} handler must carry a command")
        return
    validate_codex_hook_command_target(command, plugin_root, where, errors)


def _validate_hook_group(
    group: object, where: str, plugin_root: Path, errors: list[str]
) -> None:
    if not isinstance(group, dict):
        errors.append(f"{where} group must be an object")
        return
    matcher = group.get("matcher")
    if matcher is not None and (
        not isinstance(matcher, str) or not is_plausible_hook_matcher(matcher)
    ):
        errors.append(f"{where} matcher is not a plausible tool pattern")
    handlers = group.get("hooks")
    if not isinstance(handlers, list) or not handlers:
        errors.append(f"{where} must have at least one handler")
        return
    for handler in handlers:
        _validate_hook_handler(handler, where, plugin_root, errors)


def _validate_hook_event(
    event: str, groups: object, prefix: str, plugin_root: Path, errors: list[str]
) -> None:
    if event not in CODEX_RECOGNIZED_HOOK_EVENTS:
        errors.append(f"{prefix} hooks has unrecognized event {event!r}")
        return
    where = f"{prefix} hooks.{event}"
    if not isinstance(groups, list) or not groups:
        errors.append(f"{where} must be a non-empty list")
        return
    for group in groups:
        _validate_hook_group(group, where, plugin_root, errors)


def _validate_codex_hook_payload(
    payload: JsonObject,
    config_path: Path,
    plugin_root: Path,
    *,
    plugin_name: str,
    errors: list[str],
) -> None:
    """Minimum shape every plugin's Codex hook manifest must satisfy,
    regardless of which events it declares: a recognized event key, a
    plausible matcher where one is given, each hook entry carrying a
    command, and any file that command runs living inside the plugin."""
    pinned = PINNED_CODEX_HOOKS.get(plugin_name)
    if pinned is not None:
        validate_pinned_codex_hooks(
            payload, pinned, config_path, plugin_root, plugin_name, errors
        )
        return
    hooks = payload.get("hooks")
    prefix = f"{config_path} {plugin_name}"
    if not isinstance(hooks, dict) or not hooks:
        errors.append(f"{prefix} hooks must be a non-empty object")
        return
    for event, groups in hooks.items():
        _validate_hook_event(event, groups, prefix, plugin_root, errors)
    if GATE_HOOK_EVENTS & set(hooks):
        # Presence, not exact-set equality, decides whether the gate convention's
        # strict pinning applies -- see GATE_HOOK_EVENTS in hook_pins.py. An extra
        # event key still fails, but as its own assertion here, so it cannot be used
        # to skip past the matcher/timeout/handler/adapter pinning in
        # validate_codex_gate_hook_shape.
        expect(
            set(hooks) == set(GATE_HOOK_EVENTS),
            f"{config_path} {plugin_name} hooks must declare exactly "
            f"{sorted(GATE_HOOK_EVENTS)}",
            errors,
        )
        validate_codex_gate_hook_shape(
            hooks, config_path, plugin_root, plugin_name=plugin_name, errors=errors
        )
