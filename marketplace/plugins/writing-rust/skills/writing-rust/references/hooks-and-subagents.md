# Writing Rust: Hooks, Backstop Mechanics, and Subagents

## `--run` backstop details

`resolve_gate.sh --run <dir>` runs `cargo fmt --check` and clippy at the pedantic level in read-only mode. A project's own `[lints.clippy]` table governs individual lints (including reasoned narrow allows such as `must_use_candidate = allow`), while `--run` checks both crate-wide pedantic suppression surfaces without text matching:

- **Manifest:** parses `Cargo.toml` with Python `tomllib` and forces pedantic back on over any `pedantic = "allow"` spelling (inline table, sub-table, or bare string), ignoring comments.
- **Source:** runs a second read-only clippy pass forbidding `clippy::pedantic` and `warnings` and reads rustc's `forbidden_lint_groups` JSON diagnostics, catching `#![allow(clippy::pedantic)]`, `expect(...)`, `#![allow(warnings)]`, `cfg_attr`, lint lists, item-level allows, and macro-expanded attributes while leaving narrow per-lint allows alone. It cannot inspect `OUT_DIR` / `include!` or dependency-macro attributes, and exits 2 (`could not run`) if `python3`/`tomllib` is missing.

Exit codes: `0` clean, `1` violation, `2` could not run. Not sufficient alone for DONE when the project gate differs.

## MSRV check

If `Cargo.toml` declares `rust-version`, verify library and binary targets (excluding tests, benches, and examples whose dev-dependencies sit outside `rust-version`):

```sh
cargo +<msrv> check --lib --bins --all-features
```

Skip when no `rust-version` is declared. If the matching toolchain is missing, install it with `rustup toolchain install <rust-version>` and report a failed install rather than treating it as a gate failure.

## Hooks (opt-in)

PostToolUse runs after file writes/edits when gitignored `.claude/writing-rust-gate.local` exists (refused if git-tracked; persistent until removed). It runs `cargo fmt` on the single touched file and reports clippy findings without fixing them. **Re-read the file** after autofix runs.

**Stop** requires an edit to an existing Rust file from the same host, repo, and session before running the project's print-mode lint line as an advisory. The ledger entry (`rust_touch_ledger.py`) is one-shot, so Bash-only activity stays silent.

- **Claude:** reads `hooks/hooks.json` directly.
- **Codex:** selects `hooks/codex/hooks.json`, maps `apply_patch` paths into `post_edit`, and emits UI-only `systemMessage` warnings (not model-visible completion evidence). After an install or hook-definition change, start a fresh session and approve changed plugin hook definitions in `/hooks`.
- **Grok:** plugin `hooks/hooks.json` does not fire; install native hooks with `hooks/grok/install_grok_hooks.sh` -> `~/.grok/hooks/writing-rust-gate.json`. Grok PostToolUse is passive (stdout ignored for model inject); the on-disk `cargo fmt` autofix is the reliable signal.

Silence or exit 2 is unknown, not green; hooks never satisfy DONE.

## Subagent dispatch

A dispatched subagent runs in its own context and may not apply this skill or run the gate:

- **Always:** run `skills/writing-rust/resolve_gate.sh --run <dir>` on subagent output before accepting it, review the diff, and run the project's print-mode gate plus scoped tests.
- **Claude:** dispatch `rust-implementer` (`agents/rust-implementer.md`) and `rust-reviewer` (`agents/rust-reviewer.md`). Marketplace installs vendor them automatically; for an uninstalled checkout, place them in `.claude/agents/` or paste the fallback checklist below.
- **Codex:** Codex reads custom agents from `~/.codex/agents/` (personal scope only; it never reads `.codex/agents/` in a project). `hooks/codex/install_codex_hooks.sh` copies `agents/rust-implementer.toml` and `agents/rust-reviewer.toml` there (`codex plugin add` does not); target them via `spawn_agent`.

Fallback checklist if a generic subagent is used:

> Borrow, don't clone by reflex — split the borrow or restructure the type first; `Arc<Mutex<T>>` by reflex is usually message passing; prefer `#[expect(..., reason = "...")]` and the `strict-lints.toml` + `clippy.toml` + `ast-grep/sgconfig.yml` baselines; every `unsafe` block carries a `// SAFETY:` invariant comment; never suppress; then run `cargo fmt --check` + clippy pedantic + scoped `cargo test` on what you touched.
