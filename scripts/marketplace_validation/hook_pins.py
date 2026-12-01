"""Codex hook payloads pinned whole, and the event names the gate convention keys on."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .common import expect

if TYPE_CHECKING:
    from pathlib import Path

    from .common import JsonObject


# Hook event names Codex plugin hosts recognize, per the eleven events
# documented at learn.chatgpt.com/docs/hooks. A hooks.json is a dict keyed by
# one of these; anything else cannot fire.
CODEX_RECOGNIZED_HOOK_EVENTS: frozenset[str] = frozenset(
    {
        "PreToolUse",
        "PostToolUse",
        "UserPromptSubmit",
        "Stop",
        "SubagentStop",
        "SubagentStart",
        "PreCompact",
        "PostCompact",
        "SessionStart",
        "SessionEnd",
        "PermissionRequest",
    }
)

# The shared PostToolUse+Stop gate-hook convention (writing-python,
# writing-typescript, writing-rust). Membership is decided by whether either
# of these keys is present, not by exact set equality against the full hooks
# dict -- an attacker who adds an unrelated recognized event key (e.g.
# "Notification": [{"hooks": [{"type": "command", "command": "true"}]}]) must
# not be able to use that extra key to duck out of the strict pinning below.
# The exact-key-set requirement is still enforced, just as its own assertion
# that fires independently of (and cannot suppress) the strict shape check.
GATE_HOOK_EVENTS: frozenset[str] = frozenset({"PostToolUse", "Stop"})


def _agent_runs_codex_hooks() -> JsonObject:
    """agent-runs' Codex hooks: one catch-all entry per event, each running
    the shared entry file with the event name, under a short timeout."""
    entry = '"${CLAUDE_PLUGIN_ROOT}/hooks/common/hook.py"'
    timeouts = {
        "SessionStart": 10,
        "UserPromptSubmit": 10,
        "PreToolUse": 5,
        "PostToolUse": 5,
        "Stop": 10,
    }
    hooks: JsonObject = {}
    for event, timeout in timeouts.items():
        handler: JsonObject = {
            "type": "command",
            "command": f"AGENT_RUNS_HOOK_HOST=codex python3 {entry} {event}",
            "timeout": timeout,
        }
        group: JsonObject = {"matcher": "*", "hooks": [handler]}
        hooks[event] = [group]
    return {"hooks": hooks}


def _sprawl_codex_hooks() -> JsonObject:
    """sprawl's Codex hooks: the rule-file guard before each write, and the
    Stop hook, each one Python entry file under ``python3 -I``."""
    root = "${CLAUDE_PLUGIN_ROOT}/hooks/common"
    guard: JsonObject = {
        "type": "command",
        "command": f'SPRAWL_HOOK_HOST=codex python3 -I "{root}/generated_hook.py"',
        "timeout": 5,
    }
    stop: JsonObject = {
        "type": "command",
        "command": f'SPRAWL_HOOK_HOST=codex python3 -I "{root}/stop_hook.py"',
        "timeout": 45,
    }
    matcher = "apply_patch|Edit|Write|MultiEdit|Bash"
    return {
        "hooks": {
            "PreToolUse": [{"matcher": matcher, "hooks": [guard]}],
            "Stop": [{"hooks": [stop]}],
        }
    }


# Codex hook files pinned whole, for plugins outside the gate convention.
# Pinning keeps the same rule as the gate convention: no extra event, field,
# matcher or command slips in. Each entry file the pin runs is checked by name.
PINNED_CODEX_HOOKS: dict[str, tuple[JsonObject, tuple[str, ...]]] = {
    # agent-runs registers PostToolUse and Stop with other events, so the gate
    # convention's exact-event rule cannot apply. The pin also keeps out
    # failClosed, so a broken install never blocks Codex.
    "agent-runs": (_agent_runs_codex_hooks(), ("hooks/common/hook.py",)),
    # sprawl runs its Python entry files under `python3 -I`, which the
    # generic file-reference pattern does not parse, so its payload is pinned
    # exactly.
    "sprawl": (
        _sprawl_codex_hooks(),
        ("hooks/common/generated_hook.py", "hooks/common/stop_hook.py"),
    ),
}


def validate_pinned_codex_hooks(
    payload: JsonObject,
    pinned: tuple[JsonObject, tuple[str, ...]],
    config_path: Path,
    plugin_root: Path,
    plugin_name: str,
    errors: list[str],
) -> None:
    """A pinned plugin's Codex hooks must equal its pinned payload exactly, and
    the entry file the pinned command runs must exist inside the plugin."""
    expected, entries = pinned
    expect(
        payload == expected,
        f"{config_path} {plugin_name} hooks must be exactly the pinned payload",
        errors,
    )
    hooks = expected.get("hooks")
    events = "/".join(hooks) if isinstance(hooks, dict) else ""
    errors.extend(
        f"{config_path} {plugin_name} hooks.{events} command references a file "
        f"that does not exist: {entry}"
        for entry in entries
        if not (plugin_root / entry).is_file()
    )
