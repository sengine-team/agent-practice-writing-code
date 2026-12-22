# Rust conventions — <project>

Read by the `writing-rust` skill on invocation. Project deltas only; the gate-resolution order,
the ownership traps, and the suppression policy live in the plugin.

## Gate
- <How this repo runs the gate. The skill looks, in order, for a `[gate]` table in
  `rust-conventions.toml` (the way to name your commands outright), then a Makefile, justfile, mise
  tasks, Taskfile, cargo aliases or an xtask crate with lint and test, then a clearly named script
  under `scripts/`, `bin/` or `tools/`; only then does it use a `Cargo.toml` `[lints.clippy]`
  table, or raw cargo with `-W clippy::pedantic -D warnings`, and it says so. To be explicit, put
  this beside the repo root `Cargo.toml`:

      [gate]
      lint = "./ci/lint"
      test = "./ci/test"
      format = "./ci/fmt"   # optional

  Or name a runner file: `makefile = "Makefile"` or `justfile = "justfile"`.>
- Scoped tests during iteration: `cargo test -p <crate touched>`. Full-workspace
  `cargo clippy --workspace ...` is reserved for before merge.
- DONE = this project's print-mode gate + scoped tests on what you touched. `cargo fmt --check` +
  clippy pedantic + scoped `cargo test`; a green `cargo test` alone is not DONE.
  `resolve_gate.sh --run` is a uniform host-agnostic backstop only, not sufficient alone for DONE
  when the project gate differs; hooks are advisory and never satisfy DONE.

## Writing-rust PostToolUse opt-in (local only)
- Claude and Codex load plugin-owned hooks. Grok first requires
  `hooks/grok/install_grok_hooks.sh` to install its native global hook.
- After the host hook is available, create an **empty, gitignored** file at
  `.claude/writing-rust-gate.local`. Do not commit it (the helper refuses a tracked marker).
- The opt-in marker is persistent until you remove it. This persistent marker enables the
  installed Grok hook as well as the Claude and Codex hooks. Without it, the hook is a no-op.
  Silence or exit-2 is unknown, not green.
- Claude, Codex, and Grok run Stop only after the same host touched an existing Rust file in the
  same repo and session. The Rust-touch ledger entry is one-shot. Bash-only activity stays
  silent.
- Codex loads plugin-owned hooks from `hooks/codex/hooks.json`. Its `systemMessage` warnings are
  visible in the UI/event stream, not model-visible completion evidence. After installing or
  changing hooks, start a fresh session and approve changed plugin hook definitions in `/hooks`.

## Deltas the resolver can't infer
- MSRV: `<rust-version in Cargo.toml, if this project pins one>` — the gate runs
  `cargo +<msrv> check --lib --bins --all-features` against it when set, and skips the step
  entirely when no `rust-version` is declared.
- `avoid-breaking-exported-api` in this project's own `clippy.toml`: `strict-lints.toml` cannot
  restore the 15 lints clippy silences on public items by default (see `rust-api.md`); set
  `avoid-breaking-exported-api = false` there if this project wants that coverage back.
- <Project-specific budgets/scripts, e.g. a workspace-wide MIRI or `cargo deny` step — or delete
  this line.>
