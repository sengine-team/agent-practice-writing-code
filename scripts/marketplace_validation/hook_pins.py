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

# The shared PostToolUse+Stop gate-hook convention (writing-python,
# writing-typescript, writing-rust). Membership is decided by whether either
# of these keys is present, not by exact set equality against the full hooks
# dict -- an attacker who adds an unrelated recognized event key (e.g.
# "Notification": [{"hooks": [{"type": "command", "command": "true"}]}]) must
# not be able to use that extra key to duck out of the strict pinning below.
# The exact-key-set requirement is still enforced, just as its own assertion
# that fires independently of (and cannot suppress) the strict shape check.
GATE_HOOK_EVENTS: frozenset[str] = frozenset({"PostToolUse", "Stop"})
