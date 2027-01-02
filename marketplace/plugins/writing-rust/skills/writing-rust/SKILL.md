---
name: writing-rust
description: >
  Use when writing or editing Rust under a cargo fmt + clippy pedantic gate.
  Positive: implementing or changing Rust, fixing clippy or borrow-checker errors, adding or
  scoping tests, unsafe or FFI work, running the mandatory gate.
  Negative: pure markdown or docs with no Rust, non-Rust languages, unrelated tooling,
  prose-only readability work (use write-readably / edit-for-readability).
---

# Writing Rust

Conventions are enforced by rustc, clippy (`strict-lints.toml` + `clippy.toml`), and `ast-grep/sgconfig.yml`. Project settings win (config-as-spec): resolve the gate, run it on touched code, fix what it reports.

**DONE** = resolved print-mode gate (`cargo fmt --check` + clippy pedantic + scoped `cargo test`); a green `cargo test` alone is not DONE. `resolve_gate.sh --run <dir>` is the read-only backstop (checks fmt, clippy pedantic, and manifest/source pedantic-group suppressions; exit 0 clean, 1 violation, 2 could not run), not sufficient alone when the project gate differs. Hooks (opt-in via gitignored `.claude/writing-rust-gate.local`, refused if tracked) are advisory only; silence/exit 2 is unknown, never DONE.

## 1. Resolve the gate

Run `resolve_gate.sh <dir>` first (checks `rust-conventions.toml`, project runners, custom scripts, or raw cargo defaults). Tell the user if a runner was skipped or `candidate:`/`ask:` was emitted.

Raw cargo defaults (house flag order: `-W clippy::pedantic` before `-D warnings`; last mention wins only when repeating a lint):

```sh
cargo fmt --check
cargo clippy --all-targets --all-features -- -W clippy::pedantic -D warnings
cargo test -p <crate touched>
```

`cargo test` runs library doctests (`cargo clippy --all-targets` does not). If `Cargo.toml` sets `rust-version`, verify MSRV (`cargo +<msrv> check --lib --bins --all-features`). Backstop mechanics, MSRV toolchains, and hooks: [references/hooks-and-subagents.md](references/hooks-and-subagents.md).

## 2. Run it, tiered

Scope clippy (`-p <crate>`) and tests while iterating; run `--workspace` before merge:

```sh
cargo clippy -p <crate touched> --all-targets --all-features -- -W clippy::pedantic -D warnings
cargo clippy --workspace --all-targets --all-features -- -W clippy::pedantic -D warnings
```

Re-run the exact failing gate after each fix. Read `.rust-conventions.md` if present. For deterministic performance tests on scanners/collectors/services, use `performance-budgets` (`agent-practice-perf`).

## 3. Structure ownership right the first time

1. Parameters borrow (`&str`, `&[T]`, `impl AsRef<Path>`) and returns own.
2. Do not reach for `.clone()` as the first answer to a borrow error — split the borrow or restructure first; cloning is the right answer once the cost has been weighed and found small.
3. `Arc<Mutex<T>>` reached for by reflex is usually a message-passing problem wearing a lock.
4. A lifetime parameter on a struct is a promise to every caller; prefer owned fields unless borrowing is the type's purpose.
5. `impl Trait`, generic parameters, and `dyn Trait` are three different contracts; choose by whether callers name the type or mix types.
6. Iterate rather than index; never `collect()` into a `Vec` only to iterate immediately.

## 4. Suppression policy and judgment

`strict-lints.toml`, `clippy.toml`, and `ast-grep/sgconfig.yml` enforce the mechanical subset. Author discipline:

1. Narrowest `#[expect(..., reason = "...")]`; crate-level allows stay in `strict-lints.toml`.
2. No `unwrap()` in library code; `expect()` only with an immediately proven invariant named in the message.
3. Every `unsafe` block carries a `// SAFETY:` invariant comment ([rust-unsafe.md](rust-unsafe.md)).
4. No lossy `as` casts (`try_into()`/`.into()`, or range-checked `#[expect]`ed `as` for float<->int).
5. `.clone()` is not a suppression tool.

Hand-check what tools miss (unexamined `.clone()`, unsigned subtraction wrap/panic, single-threaded `Arc<Mutex<T>>`, quadratic `.contains()`, loop `+=` without capacity, float `==` in `eq`-named helpers, exported-API lints): [references/suppression-and-judgment.md](references/suppression-and-judgment.md).

## Load only the needed reference

- Backstop, MSRV, hooks, subagent setup: [references/hooks-and-subagents.md](references/hooks-and-subagents.md)
- Baselines, suppression examples, judgment rules: [references/suppression-and-judgment.md](references/suppression-and-judgment.md)
- Edition & MSRV: [rust-versions.md](rust-versions.md) | Errors: [rust-errors.md](rust-errors.md) | Async/concurrency: [rust-async.md](rust-async.md)
- Antipatterns: [rust-antipatterns.md](rust-antipatterns.md) | Testing: [rust-testing.md](rust-testing.md) | Unsafe/FFI: [rust-unsafe.md](rust-unsafe.md)
- Serde: [rust-serde.md](rust-serde.md) | CLI: [rust-cli.md](rust-cli.md) | Services: [rust-services.md](rust-services.md) | API/semver: [rust-api.md](rust-api.md)
- Planned (not shipped yet): `rust-embedded.md`, `rust-brownfield.md`

## Review and subagent dispatch

After the mandatory gate (`cargo fmt --check`, clippy pedantic, scoped tests), read [../../review-policy.json](../../review-policy.json). Skip review only for a positively established tiny mechanical change; otherwise review via `local-code-review` or `rust-reviewer` (1 reviewer default, max 2 unasked). High-severity findings block completion; re-run the exact gate after fixes.

Treat delegated `rust-implementer` output as unverified: run the resolved gate + scoped tests (and `resolve_gate.sh --run <dir>`). Host setup (Claude and Codex `~/.codex/agents/` personal scope only): [references/hooks-and-subagents.md](references/hooks-and-subagents.md).
