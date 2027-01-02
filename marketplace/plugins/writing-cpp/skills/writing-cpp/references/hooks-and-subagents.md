# Writing C++: Hooks and Subagent Dispatch

## Hooks (opt-in)

Create gitignored `.claude/writing-cpp-gate.local` to opt in; hooks refuse if tracked.

PostToolUse runs `clang-format -i --fallback-style=none` on the touched C++ file (`.h` only when compiled as C++ or beside `.cpp`/`.cc`/`.cxx`), then `resolve_gate.sh --run` (tidy, suppressions, AST rules) as advisory. **Re-read the file** if formatted.

**Stop** fires once per session after a C++ edit and runs `lint:` plus `check_suppressions.sh --changed-since HEAD` as advisory. Hooks never run `ctest` and stay silent when a check cannot run.

- **Claude:** reads `hooks/hooks.json`.
- **Codex:** selects `hooks/codex/hooks.json`; outputs UI-only `systemMessage`. Restart the session and approve changed hooks in `/hooks`.
- **Grok:** install global `~/.grok/hooks/writing-cpp-gate.json` via `hooks/grok/install_grok_hooks.sh`. PostToolUse is passive; silence or exit 2 is unknown, not green; hooks never satisfy DONE.

## Subagent dispatch

Never trust a subagent to apply this skill or run the gate:

- **Always:** run the resolved gate plus scoped tests on subagent output (`skills/writing-cpp/resolve_gate.sh --run <dir>` is the read-only backstop and not DONE when the project gate differs; hooks never satisfy DONE). Reject added suppressions or config edits; `check_suppressions.sh --changed-since <rev>` verifies added lines.
- **Claude:** dispatch `cpp-implementer` (`agents/cpp-implementer.md`) and review with `cpp-reviewer`.
- **Codex:** custom agents live in `~/.codex/agents/` (personal scope only; Codex never reads `.codex/agents/` in a project). `hooks/codex/install_codex_hooks.sh` installs `cpp-implementer.toml` and `cpp-reviewer.toml`, invoked via `spawn_agent`.

Fallback checklist if a generic subagent is used:

> Own with `unique_ptr` or a container, never raw `new`; never store a `string_view`/`span` past its owner; no escaping `[&]`/`[this]` lambdas; every `NOLINT` names a check and reason; every cast/`memcpy`/placement `new` carries `// INVARIANT:`; no swallowing `catch (...)`; never edit project config to pass; run format, strict build, clang-tidy, suppressions, AST checks, and `ctest --no-tests=error`.
