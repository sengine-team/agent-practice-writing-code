"""Strict shape checks for the shared PostToolUse and Stop gate-hook convention."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .common import expect
from .gate_hook_handler import (
    HandlerExpectation,
    HandlerLocation,
    validate_codex_gate_handler,
)

if TYPE_CHECKING:
    from pathlib import Path

    from .common import JsonObject


def validate_codex_gate_hook_shape(
    hooks: JsonObject,
    config_path: Path,
    plugin_root: Path,
    *,
    plugin_name: str,
    errors: list[str],
) -> None:
    """Strict shape for the gate-hook convention shared by every Codex
    language plugin (writing-python, writing-typescript, writing-rust): a
    PostToolUse hook that runs the shared post-edit adapter on tool-name
    matches, and an unmatched Stop hook that runs a coarse-check adapter.
    The matcher, handler field set, and both timeouts are fixed by this
    shared convention. Only the Stop adapter's filename is plugin-specific
    (e.g. codex_coarse_typecheck.sh vs codex_coarse_check.sh), so that one
    is checked by directory and naming convention rather than pinned to a
    single filename."""
    post_groups = hooks.get("PostToolUse")
    if (
        not isinstance(post_groups, list)
        or len(post_groups) != 1
        or not isinstance(post_groups[0], dict)
    ):
        errors.append(
            f"{config_path} {plugin_name} hooks.PostToolUse must have one group"
        )
        return
    stop_groups = hooks.get("Stop")
    if (
        not isinstance(stop_groups, list)
        or len(stop_groups) != 1
        or not isinstance(stop_groups[0], dict)
    ):
        errors.append(f"{config_path} {plugin_name} hooks.Stop must have one group")
        return
    post_group = post_groups[0]
    stop_group = stop_groups[0]
    # Close the group-level field set the same way the handler dict's is closed
    # below (see validate_codex_gate_handler). Without this, an extra field
    # sibling to "matcher"/"hooks" (e.g. {"matcher": ..., "hooks": [...],
    # "extra_field": "malicious"}) passes silently: nothing else in this
    # function inspects the group's own key set, only what "matcher" and
    # "hooks" individually contain. Confirmed against what writing-python,
    # writing-rust, and writing-typescript actually ship: every PostToolUse
    # group is exactly {"matcher", "hooks"}; every Stop group is exactly
    # {"hooks"}.
    expect(
        set(post_group) == {"matcher", "hooks"},
        f"{config_path} {plugin_name} hooks.PostToolUse group fields are invalid",
        errors,
    )
    expect(
        set(stop_group) == {"hooks"},
        f"{config_path} {plugin_name} hooks.Stop group fields are invalid",
        errors,
    )
    expect(
        post_group.get("matcher") == "apply_patch|Edit|Write",
        f"{config_path} {plugin_name} hooks.PostToolUse matcher is invalid",
        errors,
    )
    expect(
        "matcher" not in stop_group,
        f"{config_path} {plugin_name} hooks.Stop must omit matcher",
        errors,
    )
    validate_codex_gate_handler(
        post_group,
        plugin_root,
        HandlerLocation(config_path, plugin_name, "PostToolUse"),
        HandlerExpectation(
            expected_command='bash "${CLAUDE_PLUGIN_ROOT}/hooks/common/codex_post_edit.sh"',
            expected_timeout=120,
        ),
        errors,
    )
    validate_codex_gate_handler(
        stop_group,
        plugin_root,
        HandlerLocation(config_path, plugin_name, "Stop"),
        HandlerExpectation(
            expected_command=None,
            expected_timeout=300,
            required_dir="hooks/common",
            required_prefix="codex_",
        ),
        errors,
    )
