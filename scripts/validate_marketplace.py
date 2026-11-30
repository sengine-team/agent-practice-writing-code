from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import TypeGuard

ROOT = Path(__file__).resolve().parents[1]

type JsonValue = (
    str | int | float | bool | dict[str, "JsonValue"] | list["JsonValue"] | None
)
type JsonObject = dict[str, JsonValue]

from build_marketplace import BUILD_MARKER, MARKETPLACE_BASENAME  # noqa: E402
from components import load_components  # noqa: E402

ALLOWED_INSTALLATION_POLICIES: frozenset[str] = frozenset(
    {"NOT_AVAILABLE", "AVAILABLE", "INSTALLED_BY_DEFAULT"}
)
CODEX_ALLOWED_MANIFEST_KEYS: frozenset[str] = frozenset(
    {
        "name",
        "version",
        "description",
        "author",
        "homepage",
        "repository",
        "license",
        "keywords",
        "skills",
        "apps",
        "mcpServers",
        "hooks",
        "interface",
    }
)


def validate(dist_root: Path) -> list[str]:
    """Validate all staged Claude + Codex marketplaces under dist_root."""
    errors: list[str] = []
    for host in ("claude", "codex"):
        for mode in ("local", "repo"):
            _validate_staged_marketplace(
                host=host, mode=mode, dist_root=dist_root, errors=errors
            )
    return errors


def main() -> int:
    """CLI entry point; defaults dist_root to <repo>/dist/."""
    dist_root = ROOT / "dist"
    errors = validate(dist_root)
    if errors:
        for error in errors:
            print(f"marketplace validation failed: {error}", file=sys.stderr)
        return 1
    print("Staged marketplace validation passed")
    return 0


# ---------------------------------------------------------------------------
# Top-level per-target validation
# ---------------------------------------------------------------------------


def _validate_staged_marketplace(
    *, host: str, mode: str, dist_root: Path, errors: list[str]
) -> None:
    target = dist_root / f"{host}-{mode}"
    _expect(
        (target / BUILD_MARKER).is_file(),
        f"{target} missing build marker",
        errors,
    )
    if host == "claude":
        marketplace = _read_json(target / ".claude-plugin" / "marketplace.json", errors)
        _validate_claude_marketplace(marketplace, target, mode, errors)
    else:
        marketplace = _read_json(
            target / ".agents" / "plugins" / "marketplace.json", errors
        )
        _validate_codex_marketplace(marketplace, target, mode, errors)


# ---------------------------------------------------------------------------
# Marketplace-level checks
# ---------------------------------------------------------------------------


def _validate_claude_marketplace(
    marketplace: JsonObject | None,
    target: Path,
    mode: str,
    errors: list[str],
) -> None:
    if marketplace is None:
        return
    _expect(
        marketplace.get("name") == f"{MARKETPLACE_BASENAME}-{mode}",
        f"{target} marketplace name must be {MARKETPLACE_BASENAME}-{mode}",
        errors,
    )
    _expect(
        marketplace.get("$schema")
        == "https://anthropic.com/claude-code/marketplace.schema.json",
        f"{target} marketplace $schema must be "
        "https://anthropic.com/claude-code/marketplace.schema.json",
        errors,
    )
    plugins = _json_list(marketplace.get("plugins"), f"{target} plugins", errors)
    if plugins is None:
        return
    _expect_registry_plugin_set(plugins, target=target, errors=errors)
    for item in plugins:
        entry = _json_object(item, f"{target} plugin entry", errors)
        if entry is None:
            continue
        _validate_claude_plugin_entry(entry, target, errors)


def _validate_codex_marketplace(
    marketplace: JsonObject | None,
    target: Path,
    mode: str,
    errors: list[str],
) -> None:
    if marketplace is None:
        return
    _expect(
        marketplace.get("name") == f"{MARKETPLACE_BASENAME}-{mode}",
        f"{target} marketplace name must be {MARKETPLACE_BASENAME}-{mode}",
        errors,
    )
    plugins = _json_list(marketplace.get("plugins"), f"{target} plugins", errors)
    if plugins is None:
        return
    _expect_registry_plugin_set(plugins, target=target, errors=errors)
    for item in plugins:
        entry = _json_object(item, f"{target} plugin entry", errors)
        if entry is None:
            continue
        _validate_codex_plugin_entry(entry, target, errors)


def _registry_plugin_names() -> list[str]:
    return [component.name for component in load_components(ROOT / "components.toml")]


def _expect_registry_plugin_set(
    plugins: list[JsonValue], *, target: Path, errors: list[str]
) -> None:
    """Require staged plugin names to match the component registry order and set."""
    names: list[str] = []
    for item in plugins:
        if isinstance(item, dict):
            name = item.get("name")
            if isinstance(name, str):
                names.append(name)
    expected = _registry_plugin_names()
    _expect(
        names == expected,
        f"{target} plugins must match components.toml order: expected {expected}, got {names}",
        errors,
    )


# ---------------------------------------------------------------------------
# Per-plugin entry + manifest checks
# ---------------------------------------------------------------------------


def _validate_claude_plugin_entry(
    entry: JsonObject, target: Path, errors: list[str]
) -> None:
    name_val = entry.get("name")
    if not isinstance(name_val, str):
        errors.append(f"{target} plugin entry name must be a string")
        return
    name = name_val
    _expect(
        entry.get("source") == f"./plugins/{name}",
        f"{target} plugin {name} source must be ./plugins/{name}",
        errors,
    )
    plugin_root = target / "plugins" / name
    manifest_path = plugin_root / ".claude-plugin" / "plugin.json"
    manifest = _read_json(manifest_path, errors)
    if manifest is None:
        return
    _validate_manifest_common(manifest, manifest_path, errors)
    _validate_plugin_dirs(plugin_root, host="claude", errors=errors)
    _validate_managed_runtime_resources(name, plugin_root, host="claude", errors=errors)


def _validate_codex_plugin_entry(
    entry: JsonObject, target: Path, errors: list[str]
) -> None:
    name_val = entry.get("name")
    if not isinstance(name_val, str):
        errors.append(f"{target} plugin entry name must be a string")
        return
    name = name_val
    source = _json_object(entry.get("source"), f"{target} plugin {name} source", errors)
    if source is not None:
        _expect(
            source.get("source") == "local",
            f"{target} plugin {name} source.source must be local",
            errors,
        )
        _expect(
            source.get("path") == f"./plugins/{name}",
            f"{target} plugin {name} source.path must be ./plugins/{name}",
            errors,
        )
    policy = _json_object(entry.get("policy"), f"{target} plugin {name} policy", errors)
    if policy is not None:
        installation = policy.get("installation")
        _expect(
            installation in ALLOWED_INSTALLATION_POLICIES,
            f"{target} plugin {name} policy.installation must be one of "
            f"{sorted(ALLOWED_INSTALLATION_POLICIES)}",
            errors,
        )
    _expect(
        "category" in entry,
        f"{target} plugin {name} must have category",
        errors,
    )
    plugin_root = target / "plugins" / name
    manifest_path = plugin_root / ".codex-plugin" / "plugin.json"
    manifest = _read_json(manifest_path, errors)
    if manifest is None:
        return
    _validate_manifest_common(manifest, manifest_path, errors)
    _validate_codex_manifest_extras(manifest, manifest_path, errors)
    _validate_codex_hooks(manifest, manifest_path, plugin_root, errors)
    _validate_plugin_dirs(plugin_root, host="codex", errors=errors)
    _validate_managed_runtime_resources(name, plugin_root, host="codex", errors=errors)


def _validate_managed_runtime_resources(
    name: str, plugin_root: Path, *, host: str, errors: list[str]
) -> None:
    if name != "adversarial-review":
        return
    ordinary_skill = plugin_root / "skills" / name
    security_skill = plugin_root / "skills" / "security-adversarial-review"
    required = (
        ordinary_skill / "SKILL.md",
        security_skill / "SKILL.md",
        security_skill / "scripts" / "review_protocol.py",
        security_skill / "schemas" / "request.json",
        security_skill / "schemas" / "result.json",
        security_skill / "adapters" / "code-v1.json",
        security_skill / "adapters" / "decision-v1.json",
        security_skill / "references" / "hostile-content.md",
        security_skill / "references" / "prompt-templates" / "focused-reviewer.md",
        security_skill / "assets" / "review.gitignore",
    )
    for path in required:
        _expect(path.is_file(), f"{path} missing managed runtime resource", errors)
    ordinary_entries: set[str] = (
        {path.name for path in ordinary_skill.iterdir()}
        if ordinary_skill.is_dir()
        else set()
    )
    _expect(
        ordinary_entries == {"SKILL.md"},
        f"{ordinary_skill} must contain only SKILL.md",
        errors,
    )
    for directory in ("scripts", "schemas", "adapters", "references"):
        path = ordinary_skill / directory
        _expect(
            not path.exists(),
            f"{path} must not be bundled with the ordinary skill",
            errors,
        )
    suffix = ".md" if host == "claude" else ".toml"
    agents = plugin_root / "agents"
    for path in agents.glob(f"*{suffix}"):
        _expect(
            path.name.startswith(f"{name}-"),
            f"{path} agent filename must be namespaced with {name}-",
            errors,
        )


def _validate_manifest_common(
    manifest: JsonObject, path: Path, errors: list[str]
) -> None:
    _expect(
        isinstance(manifest.get("name"), str), f"{path} name must be a string", errors
    )
    _expect(
        isinstance(manifest.get("version"), str),
        f"{path} version must be a string",
        errors,
    )
    _expect(
        isinstance(manifest.get("description"), str),
        f"{path} description must be a string",
        errors,
    )
    _expect(
        manifest.get("skills") == "./skills/",
        f"{path} skills must be ./skills/",
        errors,
    )
    _expect(
        "mcpServers" not in manifest,
        f"{path} must not have mcpServers",
        errors,
    )


def _validate_codex_manifest_extras(
    manifest: JsonObject, path: Path, errors: list[str]
) -> None:
    _expect(
        "agents" not in manifest,
        f"{path} must not have agents key",
        errors,
    )
    disallowed = set(manifest.keys()) - CODEX_ALLOWED_MANIFEST_KEYS
    _expect(
        not disallowed,
        f"{path} has disallowed keys: {sorted(disallowed)}",
        errors,
    )


def _validate_codex_hooks(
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
    payload = _read_json(target, errors)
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
    _expect(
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
        _expect(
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
    _expect(
        set(post_group) == {"matcher", "hooks"},
        f"{config_path} {plugin_name} hooks.PostToolUse group fields are invalid",
        errors,
    )
    _expect(
        set(stop_group) == {"hooks"},
        f"{config_path} {plugin_name} hooks.Stop group fields are invalid",
        errors,
    )
    _expect(
        post_group.get("matcher") == "apply_patch|Edit|Write",
        f"{config_path} {plugin_name} hooks.PostToolUse matcher is invalid",
        errors,
    )
    _expect(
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


def _validate_plugin_dirs(plugin_root: Path, *, host: str, errors: list[str]) -> None:
    skills_dir = plugin_root / "skills"
    agents_dir = plugin_root / "agents"
    # A plugin must contribute something: skills, agents, or both. Skills-only
    # plugins (e.g. a script-backed utility) and agents-only plugins are both
    # legitimate; what we reject is an empty plugin that contributes neither.
    _expect(
        skills_dir.is_dir() or agents_dir.is_dir(),
        f"{plugin_root} must contain a skills/ or agents/ directory",
        errors,
    )
    if not agents_dir.is_dir():
        return
    if host == "claude":
        md_files = list(agents_dir.glob("*.md"))
        _expect(
            len(md_files) >= 1,
            f"{plugin_root} agents/ must contain at least one .md file",
            errors,
        )
    else:
        toml_files = list(agents_dir.glob("*.toml"))
        _expect(
            len(toml_files) >= 1,
            f"{plugin_root} agents/ must contain at least one .toml file",
            errors,
        )


# ---------------------------------------------------------------------------
# Helpers (verbatim shapes from validate_plugin_artifacts.py, stdlib types)
# ---------------------------------------------------------------------------


def _is_json_object(v: object) -> TypeGuard[JsonObject]:
    return isinstance(v, dict)


def _read_json(path: Path, errors: list[str]) -> JsonObject | None:
    try:
        data: object = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        errors.append(f"{path} missing")
        return None
    except json.JSONDecodeError as exc:
        errors.append(f"{path} invalid JSON: {exc}")
        return None
    if not _is_json_object(data):
        errors.append(f"{path} must contain a JSON object")
        return None
    return data


def _json_object(value: JsonValue, label: str, errors: list[str]) -> JsonObject | None:
    if not isinstance(value, dict):
        errors.append(f"{label} must be a JSON object")
        return None
    return value


def _json_list(
    value: JsonValue, label: str, errors: list[str]
) -> list[JsonValue] | None:
    if not isinstance(value, list):
        errors.append(f"{label} must be a JSON list")
        return None
    return value


def _expect(condition: bool, message: str, errors: list[str]) -> None:
    if not condition:
        errors.append(message)


if __name__ == "__main__":
    sys.exit(main())
