"""The Codex hook event names, and the ones the gate convention keys on."""

from __future__ import annotations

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

# The PostToolUse+Stop gate-hook convention that the gate plugins share. A plugin's
# hooks.json follows it when either of these keys is present, not when its keys equal
# this set exactly: an unrelated recognized event key (e.g. "Notification") must not let
# a plugin duck out of the convention. The validator then requires the exact key set as
# its own assertion, so an extra key still fails.
GATE_HOOK_EVENTS: frozenset[str] = frozenset({"PostToolUse", "Stop"})
