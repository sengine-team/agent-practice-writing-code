"""Codex hook manifest checks for staged plugins."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from .common import expect, read_json

if TYPE_CHECKING:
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

# Matcher tokens this marketplace's own hook manifests actually use, across
# every host flavor (claude/codex/grok) and every plugin that ships one. A
# matcher names the tools a tool-invocation hook fires for; a token outside
# this vocabulary (e.g. "TOTALLY_WRONG") is not a plausible tool-name pattern
# even though it may be syntactically tidy.
CODEX_HOOK_MATCHER_TOKENS: frozenset[str] = frozenset(
    {
        "apply_patch",
        "write",
        "search_replace",
        "Write",
        "Edit",
        "MultiEdit",
        "NotebookEdit",
        "*",
    }
)

# Matches the first path-like argument passed to a script interpreter in a
# hook command, e.g. `bash "${CLAUDE_PLUGIN_ROOT}/hooks/common/x.sh"` or the
# unsafe `bash /etc/passwd`. Commands that never invoke an interpreter with a
# file argument (e.g. a bare `printf`) have nothing to check here.
_HOOK_COMMAND_FILE_RE = re.compile(
    r"""\b(?:bash|sh|python3?|node)\s+"?(\$\{CLAUDE_PLUGIN_ROOT\}[^"'\s]*|\.{0,2}/[^"'\s]+)"?"""
)


def _is_plausible_hook_matcher(matcher: str) -> bool:
    if not matcher:
        return False
    return all(token in CODEX_HOOK_MATCHER_TOKENS for token in matcher.split("|"))


def _hook_command_file_reference(command: str) -> str | None:
    match = _HOOK_COMMAND_FILE_RE.search(command)
    if match is None:
        return None
    return match.group(1)


def _resolve_hook_command_reference(token: str, plugin_root: Path) -> Path:
    if token.startswith("${CLAUDE_PLUGIN_ROOT}"):
        rel = token[len("${CLAUDE_PLUGIN_ROOT}") :].lstrip("/")
        return (plugin_root / rel).resolve(strict=False)
    candidate = Path(token)
    if not candidate.is_absolute():
        candidate = plugin_root / candidate
    return candidate.resolve(strict=False)


def _validate_codex_hook_command_target(
    command: str, plugin_root: Path, context: str, errors: list[str]
) -> None:
    """A hook command that invokes a script file must point at a file that
    exists inside this plugin, not an arbitrary path. Commands with no file
    reference at all (e.g. a bare shell builtin) have nothing to check."""
    token = _hook_command_file_reference(command)
    if token is None:
        return
    candidate = _resolve_hook_command_reference(token, plugin_root)
    try:
        candidate.relative_to(plugin_root.resolve())
    except ValueError:
        errors.append(f"{context} command must reference a file inside the plugin")
        return
    if not candidate.is_file():
        errors.append(f"{context} command references a file that does not exist")


def _validate_pinned_codex_hooks(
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
        _validate_pinned_codex_hooks(
            payload, pinned, config_path, plugin_root, plugin_name, errors
        )
        return
    hooks = payload.get("hooks")
    if not isinstance(hooks, dict) or not hooks:
        errors.append(f"{config_path} {plugin_name} hooks must be a non-empty object")
        return
    for event, groups in hooks.items():
        if event not in CODEX_RECOGNIZED_HOOK_EVENTS:
            errors.append(
                f"{config_path} {plugin_name} hooks has unrecognized event {event!r}"
            )
            continue
        if not isinstance(groups, list) or not groups:
            errors.append(
                f"{config_path} {plugin_name} hooks.{event} must be a non-empty list"
            )
            continue
        for group in groups:
            if not isinstance(group, dict):
                errors.append(
                    f"{config_path} {plugin_name} hooks.{event} group must be an object"
                )
                continue
            matcher = group.get("matcher")
            if matcher is not None and (
                not isinstance(matcher, str) or not _is_plausible_hook_matcher(matcher)
            ):
                errors.append(
                    f"{config_path} {plugin_name} hooks.{event} matcher is not a "
                    "plausible tool pattern"
                )
            handlers = group.get("hooks")
            if not isinstance(handlers, list) or not handlers:
                errors.append(
                    f"{config_path} {plugin_name} hooks.{event} must have at least "
                    "one handler"
                )
                continue
            for handler in handlers:
                if not isinstance(handler, dict):
                    errors.append(
                        f"{config_path} {plugin_name} hooks.{event} handler must be "
                        "an object"
                    )
                    continue
                command = handler.get("command")
                if (
                    handler.get("type") != "command"
                    or not isinstance(command, str)
                    or not command.strip()
                ):
                    errors.append(
                        f"{config_path} {plugin_name} hooks.{event} handler must "
                        "carry a command"
                    )
                    continue
                _validate_codex_hook_command_target(
                    command,
                    plugin_root,
                    f"{config_path} {plugin_name} hooks.{event}",
                    errors,
                )
    if GATE_HOOK_EVENTS & set(hooks):
        # Presence, not exact-set equality, decides whether the gate convention's
        # strict pinning applies -- see GATE_HOOK_EVENTS above. An extra event key
        # still fails, but as its own assertion here, so it cannot be used to skip
        # past the matcher/timeout/handler/adapter pinning in
        # _validate_codex_gate_hook_shape below.
        expect(
            set(hooks) == set(GATE_HOOK_EVENTS),
            f"{config_path} {plugin_name} hooks must declare exactly "
            f"{sorted(GATE_HOOK_EVENTS)}",
            errors,
        )
        _validate_codex_gate_hook_shape(
            hooks, config_path, plugin_root, plugin_name=plugin_name, errors=errors
        )


def _validate_codex_gate_hook_shape(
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
    # below (see _validate_codex_gate_handler). Without this, an extra field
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
    _validate_codex_gate_handler(
        post_group,
        config_path,
        plugin_root,
        event="PostToolUse",
        plugin_name=plugin_name,
        expected_command='bash "${CLAUDE_PLUGIN_ROOT}/hooks/common/codex_post_edit.sh"',
        expected_timeout=120,
        errors=errors,
    )
    _validate_codex_gate_handler(
        stop_group,
        config_path,
        plugin_root,
        event="Stop",
        plugin_name=plugin_name,
        expected_command=None,
        expected_timeout=300,
        errors=errors,
        required_dir="hooks/common",
        required_prefix="codex_",
    )


def _validate_codex_gate_handler(
    group: JsonObject,
    config_path: Path,
    plugin_root: Path,
    *,
    event: str,
    plugin_name: str,
    expected_command: str | None,
    expected_timeout: int,
    errors: list[str],
    required_dir: str | None = None,
    required_prefix: str | None = None,
) -> None:
    handlers = group.get("hooks")
    if (
        not isinstance(handlers, list)
        or len(handlers) != 1
        or not isinstance(handlers[0], dict)
    ):
        errors.append(
            f"{config_path} {plugin_name} hooks.{event} must have one handler"
        )
        return
    handler = handlers[0]
    if set(handler) != {"type", "command", "timeout"}:
        errors.append(
            f"{config_path} {plugin_name} hooks.{event} handler fields are invalid"
        )
    command = handler.get("command")
    command_ok = handler.get("type") == "command" and isinstance(command, str)
    if not command_ok:
        errors.append(f"{config_path} {plugin_name} hooks.{event} command is invalid")
        command = None
    elif expected_command is not None and command != expected_command:
        errors.append(f"{config_path} {plugin_name} hooks.{event} command is invalid")
    timeout_value = handler.get("timeout")
    if (
        not isinstance(timeout_value, int)
        or isinstance(timeout_value, bool)
        or timeout_value != expected_timeout
    ):
        errors.append(f"{config_path} {plugin_name} hooks.{event} timeout is invalid")
    if not isinstance(command, str):
        return
    token = _hook_command_file_reference(command)
    if token is None or not token.startswith("${CLAUDE_PLUGIN_ROOT}"):
        errors.append(
            f"{config_path} {plugin_name} hooks.{event} command must reference a "
            "plugin-root file"
        )
        return
    rel = token[len("${CLAUDE_PLUGIN_ROOT}") :].lstrip("/")
    adapter = (plugin_root / rel).resolve(strict=False)
    try:
        adapter.relative_to(plugin_root.resolve())
    except ValueError:
        errors.append(
            f"{config_path} {plugin_name} hooks.{event} adapter escapes plugin"
        )
        return
    if required_dir is not None and str(Path(rel).parent) != required_dir:
        errors.append(
            f"{config_path} {plugin_name} hooks.{event} adapter must live under "
            f"{required_dir}"
        )
    if required_prefix is not None and not Path(rel).name.startswith(required_prefix):
        errors.append(
            f"{config_path} {plugin_name} hooks.{event} adapter name must start "
            f"with {required_prefix}"
        )
    if not adapter.is_file() or adapter.stat().st_mode & 0o111 == 0:
        errors.append(
            f"{config_path} {plugin_name} hooks.{event} adapter is not executable"
        )
