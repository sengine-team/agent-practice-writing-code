# Writing Python: Hooks and Subagent Dispatch

## Hooks (opt-in)

PostToolUse runs after file writes/edits when gitignored `.claude/writing-python-gate.local` is present (refused if git-tracked). The opt-in marker is persistent until removed. When enabled, PostToolUse may **style-autofix** the single touched file (`ruff format` + isort via `ruff check --fix --select I`) and report that in context — **re-read the file** after autofix runs. Other findings (such as F401) remain advisory only.

**Stop** first requires an edit to an existing Python file from the same host, repo, and session before running a **coarse typecheck** advisory. The Python-touch ledger entry is one-shot, so Bash-only activity stays silent.

When eligible, Stop runs the project's print-mode `typecheck:` line as-is. Stop adds no path arguments and inserts no `uv sync`. A recognized `uv run <checker>` recipe runs only when the repo `.venv` contains that executable; otherwise Stop stays silent. A recognized bare checker may run from `PATH` or the repo `.venv`. Makefile and unknown recipes are project-owned, as are justfile recipes and other task runners; Stop attempts them as written, so they may sync, fetch, or install (and require their runner executable on `PATH`). Stop uses only a resolved explicit, runner, or script line; when the resolver only listed candidates, Stop stays silent. Failures are advisory only and never block Stop.

- **Claude and Grok:** share the same Python-touch guard. For Grok, Claude plugin `hooks/hooks.json` does not fire; install global native hooks with `hooks/grok/install_grok_hooks.sh` -> `~/.grok/hooks/writing-python-gate.json` (accepts camelCase `toolInput` and `write`/`search_replace`). Grok PostToolUse is passive (stdout ignored for model inject); on-disk style autofix is the reliable signal.
- **Codex:** the plugin-owned manifest selects `hooks/codex/hooks.json`. Its adapters map `apply_patch` paths into `post_edit` and translate warnings to top-level `systemMessage` (UI/event-stream only, not model-visible completion evidence). After an install or hook-definition change, start a fresh session and approve changed plugin hook definitions in `/hooks`. The repository installer removes the legacy inline Codex block after successful plugin installation; `hooks/codex/install_codex_hooks.sh --rollback` restores it for recovery only.

Silence or exit 2 is unknown, not green; hooks never satisfy DONE.

## Subagent dispatch

A dispatched subagent runs in its own context and may not apply this skill or run the gate — never rely on auto-discovery:

- **Always:** run the resolved print-mode gate plus scoped tests on subagent output before accepting it. `skills/writing-python/resolve_gate.sh --run <dir>` is the uniform read-only backstop (`ruff check` + `basedpyright` + `check_python_ast.py`, non-zero on violation), not sufficient alone for DONE when the project gate differs.
- **Claude:** dispatch `python-implementer` (`agents/python-implementer.md`) and review with `python-reviewer`. Marketplace installs vendor these agents automatically; for an uninstalled checkout, place them in `.claude/agents/` or paste the fallback checklist below.
- **Codex:** Codex reads custom agents from `~/.codex/agents/` (personal scope only; it never reads `.codex/agents/` in a project). `hooks/codex/install_codex_hooks.sh` copies `agents/python-implementer.toml` and `agents/python-reviewer.toml` there (`codex plugin add` does not); target them via `spawn_agent`.

Fallback checklist if a generic subagent is used:

> Type every signature incl. `-> None`; `@override` on overrides; `collections.abc` types under `from __future__` + `if TYPE_CHECKING:`; no `dict[str, Any]`; narrow, don't cast; never suppress; then run lint + typecheck on what you touched.
