"""Parse test for Claude PostToolUse hooks registration."""

from __future__ import annotations

import json

from conftest import PLUGIN_DIR, load_json


def test_claude_hooks_json_points_at_post_edit() -> None:
    data = load_json(PLUGIN_DIR / "hooks" / "hooks.json")
    text = json.dumps(data)
    assert "post_edit.sh" in text
    assert "PostToolUse" in text
    assert "Write" in text
    assert "Edit" in text

    post = data["hooks"]["PostToolUse"]  # type: ignore[index]
    assert isinstance(post, list) and post
    matcher = post[0]["matcher"]  # type: ignore[index]
    assert "Write" in matcher
    assert "Edit" in matcher


def test_claude_hooks_json_registers_stop_coarse_typecheck() -> None:
    data = load_json(PLUGIN_DIR / "hooks" / "hooks.json")
    text = json.dumps(data)
    assert "Stop" in text
    assert "coarse_typecheck.sh" in text
    stop = data["hooks"]["Stop"]  # type: ignore[index]
    assert isinstance(stop, list) and stop
