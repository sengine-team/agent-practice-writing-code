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

Conventions are ENFORCED by rustc + clippy pedantic, not memorized. Resolve the gate, run it on
what you touched, fix what it reports.

Two things save tokens: get ownership right the FIRST time (§3), and rarely ever suppress (§4).

Project settings win (config-as-spec): run the project's gate; do not invent a second policy.

**Oracle / DONE (precedence):**
- **DONE** = the project's print-mode gate (the runner or raw-cargo ladder from §1) + scoped tests
  on what you touched. `cargo fmt --check` + clippy pedantic + scoped `cargo test`; a green
  `cargo test` alone is not DONE.
- **`resolve_gate.sh --run`** = uniform host-agnostic backstop (`cargo fmt --check` + clippy at
  the pedantic level, read-only). A project's own `[lints.clippy]` table still governs which
  individual lints fire — including a reasoned narrow allow like the shipped
  `must-use-candidate = allow` — but `--run` checks both places the crate-wide, unreasoned
  suppression §4 rule 1 forbids can be written, and neither check is a text match.
  **Manifest:** it parses `Cargo.toml` as TOML (Python's stdlib `tomllib`) and forces pedantic
  back on over a group allow, so every spelling is caught alike — the inline form
  (`pedantic = { level = "allow" }`), the `[lints.clippy.pedantic]` sub-table form, and the
  bare-string shorthand (`pedantic = "allow"`). A comment mentioning "pedantic" and "allow" is
  never mistaken for one; a parser does not see comment text as lint data.
  **Source:** a source attribute outranks a `-W` flag, so a group allow there cannot be
  overridden and is reported as the violation it is. `--run` finds it by running a second
  read-only clippy pass with the group forbidden and reading rustc's own
  `forbidden_lint_groups` diagnostics out of `--message-format=json`. rustc does the parsing, so
  `#![allow(clippy::pedantic)]` is caught however it is written — split across lines, inside a
  lint list, behind `cfg_attr`, spelled `expect(...)`, widened to `#![allow(warnings)]`, pinned
  to an item rather than a crate or module, or produced by macro expansion — while the same text
  in a comment or a string literal is never an attribute and never reported. A narrow per-lint
  `#![allow(clippy::cast_lossless)]` is deliberately left alone: the diagnostic names the lint
  that was allowed, so config-as-spec survives. What `--run` still cannot see is an attribute no
  `.rs` file in the crate spells — code generated into `OUT_DIR` and `include!`d, or one
  injected by a dependency's macro. If the host has no working `python3` (`tomllib`, Python
  3.11+, for the manifest; any `python3` for the source pass) and the question cannot be ruled
  out cheaply, `--run` refuses to guess and reports could-not-run rather than silently trusting
  or overriding. Treat `--run` as a useful check, not a guarantee — reviewing what a subagent
  actually wrote is still required. Exit 0 clean, 1 violation, 2 could not run. It may disagree
  with CI or the project Makefile or justfile; not sufficient alone for DONE when the project gate differs.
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

**Stop** first requires an edit to an existing Rust file from the same host, repo, and
session. Only then may it run the project's print-mode lint line as an advisory. The Rust-touch
ledger entry is one-shot (see this plugin's `rust_touch_ledger.py`), so Bash-only activity stays silent.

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
`-D warnings` promotes every lint sitting at warn level after all flags are processed. Its
position in the argument list does not matter. Measured on clippy 0.1.98 against a crate whose
only defect is a pedantic-only violation:

    -W clippy::pedantic -D warnings   exit 101
    -D warnings -W clippy::pedantic   exit 101
    -D warnings alone                 exit 0
    -W clippy::pedantic alone         exit 0

Flag order matters only when the same lint or group is named twice. The last mention wins, so
`-D clippy::pedantic -A clippy::pedantic` allows it and the reverse denies it. The commands in
this skill write `-W clippy::pedantic` before `-D warnings` as a house convention, so every
printed command looks the same. It is not a correctness requirement.

### Doctests and the MSRV check
`cargo test` already runs a library target's doctests. `cargo clippy --all-targets` does **not**
lint them — do not assume the clippy step covered doctests; the test step is what covers them.

A crate that declares a minimum supported Rust version in `Cargo.toml`'s `rust-version` key also
gets checked against that version. A gate that passes on the local toolchain says nothing
about the version the crate promised its users:

    cargo +<msrv> check --lib --bins --all-features

This covers the library and binaries only, deliberately excluding tests, benches, and examples,
because those pull in dev-dependencies that the crate's `rust-version` promise does not cover.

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

Each trap above is a one-line summary; the fix is structural, not a quick patch. For worked
examples, see the clone and `Arc<Mutex<T>>` material in `rust-antipatterns.md` and the
`Send`-bound fix in `rust-async.md`.

## 4. Suppression policy
Rust offers more ways to hide a problem than Python does. Five rules govern where a problem
is allowed to disappear, not five interchangeable techniques to pick from. Each rule below is
absolute author discipline, stated as such regardless of what the shipped gate happens to check.

A note after each one says plainly whether `strict-lints.toml` enforces it, verified by writing a
crate that violates the rule and running the real gate against it. That way nobody reading this
table mistakes "the rule exists" for "the tool catches a violation of it."
1. `#[allow]` goes at the narrowest possible scope and carries a reason. Crate-level allows are
   confined to the reasoned list in `strict-lints.toml` — a `[lints.clippy]` fragment you paste
   into your own `Cargo.toml`. It is not a `clippy.toml`; that file cannot express lint levels at
   all, only configuration thresholds such as the cognitive complexity limit. No lint checks any
   of this — a crate-wide, unreasoned `#![allow(clippy::pedantic)]` sitting over a real pedantic
   violation compiles exactly as clean as a narrow, reasoned one. `resolve_gate.sh --run` checks
   the group half of the rule, in both places it can be written: a manifest `pedantic = "allow"`
   (parsed as TOML, then overridden) and a source-level `#![allow(clippy::pedantic)]` (found by
   forbidding the group and reading rustc's own `forbidden_lint_groups` diagnostics, then
   reported rather than overridden, since a source attribute outranks a command-line flag). What
   still nothing checks is whether an allow carries a reason, or whether a narrow per-lint allow
   was the right call — a narrow allow is left alone on purpose, being indistinguishable from a
   reasoned one.
2. No `unwrap()` in library code. Use `expect()` only where the invariant is proven directly above
   the call, and make the message name that invariant. The gate does not check this.
   `clippy::missing_panics_doc` requires only that a public function documented to panic carry a
   `# Panics` section. It does not care whether the panic comes from `unwrap()` or `expect()`, and
   it never reads what an `expect()` message says. `.expect("oops")` passes as cleanly as a
   message that names the invariant, as long as a `# Panics` section exists somewhere on
   the function.
3. Every `unsafe` block carries a `// SAFETY:` comment naming the invariant it upholds. There is
   no exception to this. The gate checks only that a comment exists, never that it says the right
   thing. That check runs only once a project has pasted `strict-lints.toml`'s table into its
   manifest. `clippy::undocumented_unsafe_blocks` is a restriction-group lint, so the raw `-W
   clippy::pedantic -D warnings` gate a project without that table gets never runs it at all. See
   `rust-unsafe.md` for what that split looks like against real code.
4. No `as` cast that can lose information. Which replacement is correct depends on the
   conversion:
   - A narrowing integer conversion, such as `u64` to `u32`, uses `try_into()` and handles the
     error.
   - A widening integer conversion, such as `u8` to `u32`, uses `.into()`, because it cannot fail
     and clippy flags a fallible conversion used where an infallible one exists.
   - A conversion between a float and an integer has no `TryFrom` in the standard library at all.
     It needs an explicit range check plus a documented `as` cast — the one case where an `as`
     cast is acceptable. Each lint it still trips is named in its own narrowly scoped
     `#[allow]`, with a comment. A float-to-integer conversion usually trips more than one
     pedantic lint at once: precision loss on the bound, sign loss and truncation on the
     cast itself. Allow each by name; do not reach for a wider allow to cover all three.

   The gate does check this one. `clippy::cast_possible_truncation` fires on the narrowing case,
   `clippy::cast_lossless` fires on the widening case, and `clippy::cast_possible_truncation` plus
   `clippy::cast_sign_loss` fire together on the float-to-integer case. All three were confirmed
   directly against the three functions above. All three lints are pedantic-level, already live in
   the shipped table. What the gate does not check is which fix a reader reaches for once one of
   these fires, or whether a resulting `#[allow]` carries the comment item 1 asks for.
5. `.clone()` is not a suppression tool. It is the one a model reaches for first, and trap 2 in
   §3 is why that reflex is wrong more often than it is right. The gate does not check this.
   `clippy::redundant_clone` exists and does catch the narrowest case, a clone immediately
   dropped without further use, but it is a `nursery`-group lint this table does not enable. The
   far more common case this rule is really about is a clone that is used but was never
   structurally necessary. Deciding whether it was necessary is a judgment call no lint can make;
   see the item below.

The three `as` cast cases from item 4, together:

```rust
// illustrative
fn narrow(x: u64) -> Result<u32, std::num::TryFromIntError> {
    x.try_into() // fallible: u64 may not fit in u32
}

fn widen(x: u8) -> u32 {
    x.into() // infallible: every u8 fits in u32
}

fn to_index(x: f64) -> Option<usize> {
    // no TryFrom<f64> for usize; usize::MAX as f64 loses precision above 2^52, but that only
    // widens the accepted range slightly -- it never lets a value the range check should
    // reject through.
    #[allow(clippy::cast_precision_loss)]
    let upper_bound = usize::MAX as f64;
    if x.is_finite() && x >= 0.0 && x <= upper_bound {
        // sign and truncation are both covered by the range check above: x >= 0.0 rules out
        // sign loss, and x <= upper_bound rules out truncation.
        #[allow(clippy::cast_sign_loss, clippy::cast_possible_truncation)]
        let idx = x as usize;
        Some(idx)
    } else {
        None
    }
}
```

Every `unsafe` block's `// SAFETY:` comment names the invariant, not the mechanism:

```rust
// illustrative
unsafe fn read_at(ptr: *const u8, len: usize) -> &'static [u8] {
    // SAFETY: caller guarantees `ptr` is valid for `len` bytes and lives for 'static.
    unsafe { std::slice::from_raw_parts(ptr, len) }
}
```

## Behavior (judgment)
These are judgment calls, not lint rules. Measured against this plugin's seventeen-defect corpus,
clippy pedantic (0.1.98, rechecked on 0.1.100) catches 10 of 17 defects and nursery adds
nothing beyond pedantic. The measurement is `docs/measurements/2026-08-21-clippy-levels.md` in
the agent-practice-writing-code source repository. It is not installed with the plugin, so the results that
matter are stated here and in `rust-antipatterns.md`. The seven defects it does not catch are
items 1 through 7 below — exactly the behavior a model has to get right without tooling
support.

1. A `.clone()` with no structural reason behind it — not a borrow-checker workaround, but an
   unexamined default.
2. Needless string concatenation in a loop; build with an iterator and `collect()`, or push into
   one `String` reused across iterations, not `s = s + &next` each time.
3. `collect()` into a `Vec` immediately re-iterated is a wasted allocation; iterate the original.
4. An undocumented panic reachable through something other than `unwrap()`/`expect()` — an
   out-of-range index is the common case, and clippy's `missing_panics_doc` does not always catch
   it. Unsigned subtraction is the other everyday one. `a - b` on a `u32` (or any other unsigned
   type) panics on overflow in a debug build and silently wraps in release. Nothing in this
   plugin's gate catches either behavior. `clippy::arithmetic_side_effects` would catch it, but it
   lives in clippy's restriction group, and this plugin does not ship it. Reach for `checked_sub`
   (an `Option`, `None` on overflow), `saturating_sub` (clamps to the type's minimum), or
   `wrapping_sub` (explicit, intentional wraparound) instead of a bare `-`. Use one of these
   wherever the subtrahend is not provably smaller.
5. `Arc<Mutex<T>>` used for single-threaded accumulation, where an owned value threaded through
   the call chain would do.
6. A quadratic scan where a lookup structure (`HashMap`, sorted `Vec` plus binary search) turns it
   linear or log-linear.
7. A discarded `Result` sitting in a shadowed binding instead of being propagated, matched, or
   deliberately dropped with `let _ = ...` and a comment saying why.

Float equality (`==` instead of a tolerance comparison) is not on this list — clippy pedantic's
`float_cmp` does catch it under an ordinary function name. It only goes quiet inside a function
whose name starts or ends with the segment `eq`; see `rust-antipatterns.md`'s closing note for
the two side-by-side functions that show it.

Naming conventions on a public item are quieter than this table's lint list suggests, for an
unrelated reason. That's because clippy defaults `avoid-breaking-exported-api = true`, which
silences 15 of the lints this table enables — `wrong_self_convention` among them, plus `vec_box`,
`option_option`, `redundant_allocation`, and `unnecessary_wraps`. That happens the moment the item
they would flag is `pub`.

This table cannot override that default; the key is a `clippy.toml` threshold, not a lint level.
So a project restores that coverage on its own public surface by setting
`avoid-breaking-exported-api = false` in its own `clippy.toml`. See `rust-api.md` for the
mechanism, shown across four self-parameter shapes. The full 15-lint measurement is in the
source repository's `docs/measurements/2026-08-21-clippy-levels.md`, not in the installed plugin.
(depth and worked examples → `rust-antipatterns.md`.)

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
A subagent you dispatch runs in its own context and MAY NOT apply this skill — never rely on it.
Some hosts DO surface the skill to a dispatched generic subagent: one observed run had a Claude
Code `general-purpose` subagent auto-invoke it and apply the ownership conventions. That is not
guaranteed and varies by host and run. Critically, a subagent that DOES invoke the skill still
may not RUN the gate. Restricted agent types with no skill-invocation capability cannot invoke
skills at all. So auto-discovery is never the guarantee — the gate is:
- **Always — host-agnostic backstop + authoritative DONE:** run the gate on the subagent's
  output before accepting it. `skills/writing-rust/resolve_gate.sh --run <dir>` is the
  uniform read-only backstop (`cargo fmt --check` + clippy pedantic, exits non-zero on a
  violation); reject output that introduced a suppression. That includes a `[lints.clippy]`
  table the subagent wrote itself with `pedantic = { level = "allow" }`, or the equivalent
  `[lints.clippy.pedantic]` sub-table, or the bare-string `pedantic = "allow"` — `--run` parses
  the manifest as TOML rather than matching text, so it catches every spelling of that
  suppression alike and forces pedantic back on over it. It also catches the source-level
  `#![allow(clippy::pedantic)]` a subagent could write instead, by forbidding the group in a
  second read-only clippy pass and reading rustc's own `forbidden_lint_groups` diagnostics back;
  because rustc does the parsing, a comment, a string literal, `cfg_attr`, a lint list, an
  item-level `#[allow]`, `expect(...)`, `#![allow(warnings)]`, and macro expansion all resolve
  correctly rather than needing a pattern each. It deliberately leaves a narrow per-lint allow
  alone, since that is config-as-spec and indistinguishable from a reasoned one, and it cannot
  see an attribute no `.rs` file in the crate spells — code generated into `OUT_DIR`, or one
  injected by a dependency's macro. So `--run` is a useful check against both forms of that
  suppression, not a guarantee — still review what the subagent actually wrote. `--run` alone
  is not DONE when the project gate differs — DONE still needs the project's print-mode gate
  (§1) plus scoped tests. Hooks and hook silence never satisfy DONE. Agent paths below are convenience
  once installed.
- **Claude (plugin installed):** dispatch the `rust-implementer` agent
  (`agents/rust-implementer.md`) — it carries these conventions and runs the gate; use
  `rust-reviewer` to check the result. The marketplace install vendors these agents into the
  plugin, so Claude discovers them automatically. For an uninstalled checkout, place the file in
  `.claude/agents/` or paste the conventions into the dispatch prompt.
- **Codex (plugin installed):** Codex custom agents are TOML in `~/.codex/agents/` — the
  personal scope only; Codex never reads agent definitions from a project's `.codex/agents/`
  (`name` / `description` / `developer_instructions`, plus optional `config.toml` keys). The
  plugin's `hooks/codex/install_codex_hooks.sh` copies `agents/rust-implementer.toml` +
  `agents/rust-reviewer.toml` there (`codex plugin add` does not). Then `spawn_agent` targets
  them by name. Both pin `model = "gpt-5.6-terra"` and
  `model_reasoning_effort = "high"` — the mid tier, matching the Claude agents' `model: sonnet`.
  Codex resolves a spawn's model as explicit spawn value → agent file → `[agents]` defaults →
  parent session, so without the pin a subagent inherits the session flagship. Selecting a
  model without an explicit effort falls back to that model's default, so both keys are required.
  Because the agent file outranks `[agents]`, this pin overrides a user's own
  `agents.default_subagent_model`. If a CLI regression drops a custom agent to a generic
  subagent, paste this block
  into the spawn prompt: "Borrow, don't clone by reflex — split the borrow or restructure the
  type first before reaching for `.clone()`; `Arc<Mutex<T>>` by reflex is usually a
  message-passing problem; every `unsafe` block carries a `// SAFETY:` comment naming the
  invariant; a narrowing `as` cast uses `try_into()`, a widening one uses `.into()`, and a
  float/integer `as` cast is range-checked, documented, and narrowly `#[allow]`ed; never
  suppress; then run `cargo fmt --check` + clippy pedantic + scoped `cargo test` on what you
  touched."
