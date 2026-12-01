# Python conventions — <project>

Read by the `writing-python` skill on invocation. Project deltas only; the procedure, the
strict baseline, and the gate-resolution order live in the plugin.

## Gate
- <How this repo runs the gate. The skill looks, in order, for a `[gate]` table in
  `python-conventions.toml` (the way to name your commands outright), then a Makefile, justfile,
  mise tasks, Taskfile, or nox/tox/poe/hatch/pdm with lint/typecheck/test, then a clearly named
  script under `scripts/`, `bin/` or `tools/`; only then does it fall back to
  `uv run ruff`/`basedpyright`/`pytest`, and it says so. To be explicit, put this beside the repo
  root `pyproject.toml`:

      [gate]
      lint = "./ci/lint"
      typecheck = "./ci/typecheck"
      test = "./ci/test"
      format = "./ci/format"   # optional

  Or name a runner file: `makefile = "Makefile"` or `justfile = "justfile"`.>
- A named justfile selects the exact file. With both `justfile` and `Justfile` present,
  `justfile = "Justfile"` prints `just --justfile Justfile test` for the test recipe.
  If the conventions TOML cannot be read, correct the reported file and resolve again.
- When the resolver prints Ruff defaults, replace both occurrences of `<touched>` with
  the Python files you changed. For a change to `src/read.py`, run
  `ruff check --fix -- src/read.py && ruff format -- src/read.py`. Keep the printed
  `uv run` prefix on each command when the project uses it. Quote each path containing spaces.
- Scoped tests: `uv run pytest tests/<area you changed> -q` (or `-k`). Full suite is
  integration-only, run SERIALLY.
- DONE = this project's print-mode gate + scoped tests. `resolve_gate.sh --run` is a uniform
  backstop only; hooks are advisory and never satisfy DONE.

## Writing-python PostToolUse opt-in (local only)
- Claude and Codex load plugin-owned hooks. Grok first requires `hooks/grok/install_grok_hooks.sh`
  to install its native global hook.
- After the host hook is available, create an **empty, gitignored** file at
  `.claude/writing-python-gate.local`. Do not commit it (the helper refuses a tracked marker).
- The opt-in marker is persistent until you remove it. This persistent marker enables the installed
  Grok hook as well as the Claude and Codex hooks. Without it, the hook is a no-op. Silence or exit-2
  is unknown, not green.
- Claude, Codex, and Grok run Stop only after the same host touched an existing Python file in the
  same repo and session. The Python-touch ledger entry is one-shot. Bash-only activity stays silent.
- Codex loads plugin-owned hooks from `hooks/codex/hooks.json`. Its `systemMessage` warnings are
  visible in the UI/event stream, not model-visible completion evidence. After installing or
  changing hooks, start a fresh session and approve changed plugin hook definitions in `/hooks`.
- The repository installer removes any legacy inline Codex block after installing the plugin.
  `hooks/codex/install_codex_hooks.sh --rollback` restores that block for recovery only.

## Brownfield / partial strict
- Prefer gradual zones (`executionEnvironments` / path-scoped basedpyright) over whole-tree thrash.
- Pre-existing lint outside the workset is backlog, not a Stop-time rewrite of the monorepo.
- See plugin lazy ref `python-brownfield.md` when this repo is only partially strict.

## Deltas the resolver can't infer
- First-party import package: `<your_package>` (set `[tool.ruff.lint.isort] known-first-party` to match).
- <Project-specific budgets/scripts, e.g. a module-size check — or delete this line.>
- Opt-in ruff families for this repo: none beyond the baseline. Add any of
  `T20`/`TRY`/`ISC`/`ERA`/`PLR`/`PLW`/`S` if wanted (`T20`/`print` only if this repo has no
  intentional CLI/print output).
- DI frameworks (FastAPI `Depends()`, Click): add
  `[tool.ruff.lint.flake8-bugbear] extend-immutable-calls = ["fastapi.Depends", ...]` to avoid B008.
