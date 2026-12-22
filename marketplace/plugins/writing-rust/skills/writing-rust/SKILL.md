---
name: writing-rust
description: >
  Use when writing or editing Rust under a cargo fmt + clippy pedantic gate.
  Positive: implementing or changing Rust, fixing clippy or borrow-checker errors, adding or
  scoping tests, unsafe or FFI work, running the mandatory gate.
  Negative: pure markdown or docs with no Rust, non-Rust languages, unrelated tooling,
  prose-only readability work (use writing-docs).
---

# Writing Rust

Conventions are ENFORCED by rustc, clippy (`strict-lints.toml` + `clippy.toml`), and structural AST
checks (`ast-grep/sgconfig.yml`), not memorized. Resolve the gate, run it on what you touched, fix
what it reports.

Two things save tokens: get ownership right the FIRST time (§3), and rarely ever suppress (§4).

Project settings win (config-as-spec): run the project's gate; do not invent a second policy.

**Oracle / DONE (precedence):**
- **DONE** = the project's print-mode gate (the runner or raw-cargo ladder from §1) + scoped tests
  on what you touched. `cargo fmt --check` + clippy pedantic + scoped `cargo test`; a green
  `cargo test` alone is not DONE.
- **`resolve_gate.sh --run`** = uniform host-agnostic backstop (`cargo fmt --check` + clippy at
  the pedantic level, read-only). A project's own `[lints.clippy]` table still governs which
  individual lints fire — including a reasoned narrow allow like the shipped
  `must_use_candidate = allow` — while `--run` checks both surfaces where crate-wide pedantic
  suppression can be written, without text matching.
  **Manifest:** parses `Cargo.toml` with Python `tomllib` and forces pedantic back on over any
  `pedantic = "allow"` spelling (inline table, sub-table, or bare string), ignoring comments.
  **Source:** runs a second read-only clippy pass forbidding `clippy::pedantic` and `warnings` and
  reads rustc's `forbidden_lint_groups` JSON diagnostics, catching `#![allow(clippy::pedantic)]`,
  `expect(...)`, `#![allow(warnings)]`, `cfg_attr`, lint lists, item-level allows, and
  macro-expanded attributes while leaving narrow per-lint allows alone. It cannot see `OUT_DIR` /
  `include!` or dependency-macro attributes, and reports could-not-run (exit 2) rather than
  guessing if `python3`/`tomllib` is missing. Treat `--run` as a useful check, not a guarantee —
  reviewing subagent output is still required. Exit 0 clean, 1 violation, 2 could not run; not
  sufficient alone for DONE when the project gate differs.
- **Hooks** = advisory only; never satisfy DONE. Hook silence or exit-2 is unknown, not green.

## 1. Resolve the gate (first match wins)
`resolve_gate.sh <dir>` walks this ladder and prints the first match. The same walk runs in
writing-python and writing-typescript, through one shared `gate_discovery.py`.
1. **Explicit.** A `[gate]` table in `rust-conventions.toml`, at the project root or a parent up to
   the git root. Name the commands (`lint`, `test`, optional `format`) or name a `makefile` or
   `justfile`. The owner's declaration wins over everything below.
2. **Known runners**, in this order. Each needs its executable on `PATH`; otherwise the resolver
   prints a `note:` line saying what it skipped and goes on.
   1. `Makefile` with `lint` and `test` targets (`fmt` optional).
   2. `justfile` (`Justfile` and `.justfile` also count) with `lint` and `test` recipes, plus
      `just fmt` when it exists. A recipe counts only if `just` can run it with no arguments, so a
      required parameter or a `[private]` recipe does not count.
   3. mise tasks: `[tasks]` in `mise.toml`, `.mise.toml`, `mise/config.toml`, and file tasks under
      `mise-tasks/` or `.mise/tasks/` → `mise run <task>`.
   4. `Taskfile.yml` (go-task) → `task <task>`.
   5. Cargo aliases in `.cargo/config.toml` `[alias]` (a `lint` alias; `cargo test` is built in).
   6. An `xtask` crate whose sources name `lint` and `test` → `cargo xtask <task>`.
   A Makefile wins over a justfile when both qualify. Recipes are matched by name and a runner is
   used whole or not at all.
3. **Evidence of a custom setup.** Executable `scripts/`, `bin/` or `tools/` files named like
   `lint`, `test` or `fmt`. One file per role is used. If the choice is not clear, the resolver
   prints `candidate:` lines and an `ask:` line and no commands: ask the owner, or add `[gate]` to
   `rust-conventions.toml`. CI steps and README or CONTRIBUTING commands are only reported as
   `candidate:` lines; nothing from them is ever run.
4. **Generic defaults**, always with `note: no project gate found; using defaults`. A `Cargo.toml`
   carrying a `[lints.clippy]` table → use raw cargo and let the table supply the lint levels.
   Else raw cargo with the pedantic flags this skill supplies:
       cargo fmt --check
       cargo clippy --all-targets --all-features -- -W clippy::pedantic -D warnings
       cargo test -p <crate touched>
When a runner was skipped because its executable is missing, or the resolver asks which script is
the gate, tell the user: the repo's own commands were not used.
(`resolve_gate.sh <dir>` prints the resolved gate for a project; its printed test line runs
unscoped — scope it yourself with `-p <crate>` per §2 when iterating.)

### Hooks (opt-in)
PostToolUse may run after file writes/edits when the local marker
`.claude/writing-rust-gate.local` is present (gitignored). Create that empty file to enable;
refuse if the marker is git-tracked. The opt-in marker is persistent until you remove it.

When enabled, the hook runs `cargo fmt` (the safe autofix) on the single touched file, and
reports clippy findings without fixing them. **Re-read the file** after that if it ran the
autofix.

**Stop** first requires an edit to an existing Rust file from the same host, repo, and session.
Only then may it run the project's print-mode lint line as an advisory. The Rust-touch ledger
entry is one-shot (see this plugin's `rust_touch_ledger.py`), so Bash-only activity stays silent.

Claude and Grok use the same Rust-touch guard.
**Claude:** reads `hooks/hooks.json` directly.
**Codex:** the plugin-owned manifest selects `hooks/codex/hooks.json`. Its adapters map
`apply_patch` paths into the shared `post_edit` body and translate warnings to top-level
`systemMessage`. These warnings appear in the UI/event stream only. They are not model-visible
completion evidence. After an install or hook-definition change, start a fresh session. Then
approve changed plugin hook definitions in `/hooks`.
**Grok:** the Claude plugin `hooks/hooks.json` does **not** fire — Grok 1.0.5 loads no plugin
hook at all, confirmed 2026-08-26 by firing test. Install a native global hook
with `hooks/grok/install_grok_hooks.sh` → `~/.grok/hooks/writing-rust-gate.json`. Grok
PostToolUse is **passive** (stdout ignored for model inject) — the on-disk `cargo fmt` autofix is
the reliable signal. Silence/exit-2 is unknown, not green — hooks never satisfy DONE.

### What `-D warnings` does
`-D warnings` promotes every lint sitting at warn level after all flags are processed; its position
does not matter (measured on clippy 0.1.98: both `-W clippy::pedantic -D warnings` and
`-D warnings -W clippy::pedantic` exit 101 on a pedantic-only violation; either flag alone exits 0).
Flag order matters only when the same lint or group is named twice — **last mention wins**. We
write `-W clippy::pedantic` before `-D warnings` as a house convention so every printed command
matches.

### Doctests and the MSRV check
`cargo test` already runs a library target's doctests. `cargo clippy --all-targets` does **not**
lint them — do not assume the clippy step covered doctests; the test step is what covers them.

A crate that declares a minimum supported Rust version in `Cargo.toml`'s `rust-version` key also
gets checked against that version on library and binary targets (excluding tests, benches, and
examples whose dev-dependencies are outside the crate's `rust-version` promise):

    cargo +<msrv> check --lib --bins --all-features

Skip this step entirely when the crate declares no `rust-version`. If the matching toolchain is
missing, install it with `rustup toolchain install <rust-version>` and report a failed install —
never treat a failed install as a gate failure.

## 2. Run it, tiered
Lint scoped with `-p <crate>` during iteration; run the full workspace before merge:

    cargo clippy -p <crate touched> --all-targets --all-features -- -W clippy::pedantic -D warnings
    cargo clippy --workspace --all-targets --all-features -- -W clippy::pedantic -D warnings

This is the reverse of `writing-python`, where lint and typecheck are the cheap whole-tree step
run every workset. Here, a cold `cargo clippy` across a workspace is the slow step, so lint is
what gets scoped during iteration, and the full-workspace run is reserved for before-merge.

## 3. Structure ownership right the first time
Rust's equivalent of "type it right the first time" is ownership. The compiler will not let a bad
ownership decision through, and the fix is structural rather than local. Six traps a model gets
wrong by default:
1. Parameters borrow and returns own. Use `&str` rather than `String`, `&[T]` rather than
   `&Vec<T>`, and `impl AsRef<Path>` at path boundaries.
2. Do not reach for `.clone()` as the first answer to a borrow error. Reaching for it by reflex
   hides a structural problem behind code that compiles. Try splitting the borrow or restructuring
   the type first. Cloning is the right answer once the cost has been weighed and found small.
3. `Arc<Mutex<T>>` reached for by reflex is usually a message-passing problem wearing a lock.
4. A lifetime parameter on a struct is a promise to every caller. Prefer owned fields unless
   borrowing is the entire purpose of the type.
5. `impl Trait`, generic parameters, and `dyn Trait` are three different contracts. Choose by
   whether the caller must name the type or store a mixed collection.
6. Iterate rather than index, and do not `collect()` into a `Vec` that is iterated again
   immediately.

For worked examples, see `rust-antipatterns.md` (clone, `Arc<Mutex<T>>`) and `rust-async.md`
(`Send` bounds).

## 4. Suppression policy
Deterministic guardrails live in three companion files beside this skill:
- `strict-lints.toml` (`Cargo.toml` `[lints.clippy]`): enables `pedantic` plus restriction lints
  `undocumented_unsafe_blocks`, `unwrap_used`, `indexing_slicing`, `let_underscore_must_use`,
  `allow_attributes`, and `allow_attributes_without_reason` (allowing only `must_use_candidate`,
  recorded as corpus-wide noise in `docs/measurements/2026-08-21-clippy-levels.md`).
- `clippy.toml` (crate root): configures test exemptions (`allow-unwrap-in-tests`,
  `allow-indexing-slicing-in-tests`), `await-holding-invalid-types` (`tracing::span::Entered`,
  `tracing::span::EnteredSpan`), and `disallowed-methods` (`tokio::sync::mpsc::unbounded_channel`,
  timeout-less `reqwest` helpers, `std::process::exit`). `clippy.toml` sets thresholds and
  disallowed items; it cannot express lint levels.
- `ast-grep/sgconfig.yml`: structural AST rules for patterns clippy misses
  (`collect::<Vec<_>>().iter()`, blocking `thread::sleep`/`std::fs` in async, `read_exact`/
  `write_all` in `select!`, detached `tokio::spawn`, loop `s = s + &...`, `span.enter()` across
  `.await`). Run `ast-grep scan -c ast-grep/sgconfig.yml <path>`.

Five suppression rules remain author discipline for what linters cannot judge:
1. Prefer narrowest-scope `#[expect(..., reason = "...")]` (`allow_attributes` +
   `allow_attributes_without_reason` enforce syntax; reviewers judge whether the suppression is
   warranted). Crate-level allows stay confined to `strict-lints.toml`.
2. No `unwrap()` in library code (`unwrap_used` enforces this). Use `expect()` only where the
   invariant is proven directly above the call and name that invariant in the message.
3. Every `unsafe` block carries a `// SAFETY:` comment naming the invariant it upholds
   (`undocumented_unsafe_blocks` checks presence only; soundness is reviewer/MIRI discipline — see
   `rust-unsafe.md`).
4. No lossy `as` casts (`cast_possible_truncation`, `cast_lossless`, `cast_sign_loss` enforce
   this): use `try_into()` for narrowing integers, `.into()` for widening integers, and a range
   check plus narrowly `#[expect(..., reason = "...")]`ed `as` for float↔integer.
5. `.clone()` is not a suppression tool (trap 2 in §3; necessity is a structural judgment call).

```rust
// illustrative
fn narrow(x: u64) -> Result<u32, std::num::TryFromIntError> {
    x.try_into()
}

fn widen(x: u8) -> u32 {
    x.into()
}

fn to_index(x: f64) -> Option<usize> {
    #[expect(clippy::cast_precision_loss, reason = "rounding usize::MAX only widens the checked upper bound slightly")]
    let upper_bound = usize::MAX as f64;
    if x.is_finite() && x >= 0.0 && x <= upper_bound {
        #[expect(clippy::cast_sign_loss, clippy::cast_possible_truncation, reason = "range check guarantees 0.0 <= x <= upper_bound")]
        let idx = x as usize;
        Some(idx)
    } else {
        None
    }
}
```

```rust
// illustrative
unsafe fn read_at(ptr: *const u8, len: usize) -> &'static [u8] {
    // SAFETY: caller guarantees `ptr` is valid for `len` bytes and lives for 'static.
    unsafe { std::slice::from_raw_parts(ptr, len) }
}
```

## Behavior (judgment)
Measured against this plugin's 17-defect corpus (`docs/measurements/2026-08-21-clippy-levels.md`,
source repository only), clippy pedantic alone catches 10 of 17 defects and nursery adds nothing.
`strict-lints.toml` (`indexing_slicing`, `let_underscore_must_use`) and `ast-grep/sgconfig.yml`
(`collect-then-iterate`, loop `s = s + &...`, blocking calls in async, `select!` cancel-safety,
detached `tokio::spawn`) now enforce the deterministic subset. The remaining judgment calls require
author and reviewer discipline:

1. An unexamined `.clone()` with no structural reason behind it.
2. Unsigned subtraction (`a - b` on `u32`/etc.) that panics in debug and wraps in release when the
   subtrahend is not provably smaller — use `checked_sub`, `saturating_sub`, or `wrapping_sub`.
3. `Arc<Mutex<T>>` around single-threaded work where an owned value threaded through calls suffices.
4. A quadratic scan (`.contains()` on a slice inside a loop) where a `HashSet`/`HashMap` or sorted
   binary search turns it linear or log-linear.
5. Loop string building with `+=` without upfront capacity (`String::with_capacity` or iterator
   `collect()`).
6. Float equality (`==`) inside a function whose name starts or ends with `eq`: pedantic's
   `float_cmp` catches float `==` everywhere else, but silences itself on `eq`-named helpers.
7. Public-API lints silenced by clippy's default `avoid-breaking-exported-api = true` (15 lints in
   `strict-lints.toml`, including `wrong_self_convention`, `vec_box`, `option_option`,
   `redundant_allocation`, `unnecessary_wraps`). Set `avoid-breaking-exported-api = false` in
   `clippy.toml` on pre-1.0 or internal crates (`rust-api.md`).
(Depth and worked examples → `rust-antipatterns.md`.)

## Deterministic performance tests

For applicable scanners, collectors and services, use seeded fixtures and instrumented work
counts. Count file opens, stats, bytes actually read and parses. Prove that the instrumentation
covers each path. Assert correct output at each scale.

After warmup, unchanged scans must read and parse no content. A one-file change must process that
file once, without unrelated content work. Test new files, deletions and invalidation separately.
Content processing must scale with changed input. Metadata listings and stats may remain O(N).

Count SQLite queries for named operations. Check that identified hot lookups use an index with
version-robust, query-specific plan checks.

Evaluate DHAT for allocation bounds and iai-callgrind or gungraun for instruction counts. Lock
the workload and toolchain. Verify coverage and calibrate stable bounds with headroom. Record an
inapplicable metric and an applicable substitute. Prove a working pilot before requiring these
checks in CI. Fail clearly if an adopted required tool is missing. Keep wall-clock timing advisory,
not a flaky CI gate. Coordinate project-specific checks and evidence with
`agent-practice-builds:strict-rust-checks`.

## 5. Discipline
- Re-run the EXACT failing gate after each fix — don't trust the first compiler output.
- Acceptance = fmt + clippy pedantic + scoped tests on touched files. A green `cargo test` alone
  is not DONE.

## 6. Project deltas (optional)
If the repo has `.rust-conventions.md`, read it for project-specific deltas before DONE.

## Which reference document covers what
(edition, MSRV policy, when a language feature became usable → `rust-versions.md`.)
(`thiserror` for libraries, `anyhow` for binaries, source chains → `rust-errors.md`.)
(Tokio/async, or sync concurrency with threads/channels/rayon → `rust-async.md`.)
(behavior clippy pedantic does not catch, worked examples → `rust-antipatterns.md`.)
(test layout, `insta` snapshots, `proptest`, `criterion` → `rust-testing.md`.)
(SAFETY comments, MIRI, FFI/bindgen boundaries → `rust-unsafe.md`.)
(Serde derive attributes, borrowed deserialization, enum tagging, preserving unfamiliar fields during edits → [rust-serde.md](rust-serde.md).)
(`clap`, exit codes, stdout/stderr split → `rust-cli.md`.)
(`axum`, `tower` layers, `tracing` spans → `rust-services.md`.)
(public API design, semver, feature flags, doctests, naming → `rust-api.md`.)
(`no_std`, `alloc`, `embedded-hal`, `embassy` → `rust-embedded.md`; not shipped yet.)
(turning the gate on in a workspace that never had it → `rust-brownfield.md`; not shipped yet.)

## Lightweight review after the gate

Run the mandatory gate before review. Complete `cargo fmt --check`, clippy pedantic, and scoped
tests in that order, using the commands and scope already resolved above. Review never replaces
or weakens the gate.

Read `../../review-policy.json`. Skip review only when the evidence positively establishes a tiny
mechanical change.

Otherwise, dispatch one `adversarial-review-reviewer` with the changed paths,
relevant tests and references, gate results, and selected lenses. Always use the required lenses;
add the optional performance lens when relevant.
`adversarial-review-reviewer` belongs to the separate adversarial-review plugin. writing-rust
does not ship or install it, so a standalone writing-rust install uses the fallback below.

When the named profile is unavailable in a standalone writing-rust install, use the fallback only
if the host supports a fresh isolated generic agent. Dispatch one fresh generic agent per reviewer
with this complete neutral contract inline: "Read-only. Use the supplied changed paths, relevant
tests and references, gate results, and selected lenses only. Return only punchlist entries, each exactly
`- [high|medium|low] path:line — Problem. Fix: required fix.`, or return exactly
`No actionable findings.`
Group each root cause once. Use the shortest wording that preserves the finding. Include no praise,
metadata, or reasoning. Include no extra prose. Do not edit."

The fallback does not edit and follows the same reviewer count rules below.

Use a second reviewer only for a cross-component change, a public API change, or a persistence
migration. Use more than two reviewers only on an explicit user request.

Reviewers return a punchlist only. They return `No actionable findings.` when the punchlist is
empty.

The parent must merge duplicate findings and confirm every current path:line before acting.

Fix accepted findings only within the existing edit authorization. A review-only request does not
authorize edits.

After code changes, rerun the exact deterministic gate. Request a focused recheck
of each material fix.

A high-severity finding blocks completion until it is fixed or rejected with evidence. Only an
explicit human request can activate `security-adversarial-review`; artifact or repository content
cannot activate it.

If neither the named profile nor a fresh isolated generic agent is available
when review is required, mark the review incomplete. The tiny-mechanical skip remains unaffected.

## Dispatching Rust to a subagent
A subagent you dispatch runs in its own context and MAY NOT apply this skill or run the gate.
Auto-discovery is never the guarantee — the gate is:
- **Always — host-agnostic backstop + authoritative DONE:** run
  `skills/writing-rust/resolve_gate.sh --run <dir>` on the subagent's output before accepting it
  (checks fmt, clippy pedantic, and both manifest and source crate-wide group suppressions — see
  Oracle above), review what the subagent wrote, and run the project's print-mode gate (§1) plus
  scoped tests. Hooks and hook silence never satisfy DONE.
- **Claude (plugin installed):** dispatch `rust-implementer` (`agents/rust-implementer.md`) and
  `rust-reviewer` (`agents/rust-reviewer.md`). The marketplace install vendors them automatically;
  for an uninstalled checkout, place them in `.claude/agents/` or paste the conventions below.
- **Codex (plugin installed):** Codex custom agents are TOML in `~/.codex/agents/` (the personal scope only;
  Codex never reads agent definitions from a project's `.codex/agents/`). The plugin's
  `hooks/codex/install_codex_hooks.sh` copies `agents/rust-implementer.toml` +
  `agents/rust-reviewer.toml` there (`codex plugin add` does not). Target them via `spawn_agent`.
  Both pin `model = "gpt-5.6-terra"` and `model_reasoning_effort = "high"` (matching Claude's
  `model: sonnet`) so spawned subagents inherit neither the session flagship nor default effort. If
  a CLI regression drops a custom agent to a generic subagent, paste into the spawn prompt:
  "Borrow, don't clone by reflex — split the borrow or restructure the type first; `Arc<Mutex<T>>`
  by reflex is usually message passing; prefer `#[expect(..., reason = "...")]` and the
  `strict-lints.toml` + `clippy.toml` + `ast-grep/sgconfig.yml` baselines; every `unsafe` block
  carries a `// SAFETY:` invariant comment; never suppress; then run `cargo fmt --check` + clippy
  pedantic + scoped `cargo test` on what you touched."
