---
name: writing-cpp
description: >
  Use when writing or editing C++ under a clang-format, strict-warning, clang-tidy and ctest
  gate. Positive: implementing or changing C++, fixing compiler warnings or clang-tidy
  findings, sanitizer failures, CMake or ctest setup, running the mandatory gate.
  Negative: pure C, markdown or docs with no C++, non-C++ languages, unrelated tooling,
  prose-only readability work (use writing-docs).
---

# Writing C++

Conventions are ENFORCED by the compilers, clang-tidy and the sanitizers, not memorized. Resolve
the gate, run it on what you touched, fix what it reports.

Three things save tokens: get ownership and lifetime right the FIRST time (§3), suppress
rarely (§4), and review by hand for the defects no tool sees (Behavior).

Project settings win, with one boundary: the author discipline in "When project rules override
these standards" always applies. Run the project's gate; do not invent a second policy.

**Oracle / DONE (precedence):**
- **DONE** = the resolved gate from §1 plus scoped tests on what you touched. The gate is
  `format`, then `lint` (configure, build with strict warnings as errors, clang-tidy), then
  `test` (`ctest` with `--no-tests=error`). A green build or a green `ctest` alone is not DONE.
- **`resolve_gate.sh --run <dir> [file...]`** = the read-only backstop. It checks format and runs
  clang-tidy on the named files, or on every tracked C++ file when none are named. It never
  builds and never runs tests. Exit 0 clean, 1 a check failed, 2 could not run. It exits 2,
  never 0, when `compile_commands.json` is missing or a tool cannot run. It is not sufficient
  for DONE when the project's gate differs, because it skips the build and the tests.
- **`resolve_gate.sh --full <dir>`** runs the printed `format`, `lint` and `test` lines in order.
- **Hooks** = advisory only; they never satisfy DONE. Hook silence is unknown, not green.

## 1. Resolve the gate (first match wins)
The gate is four steps run in order:

    clang-format --dry-run -Werror <files>
    cmake --build --preset gate            # strict warnings as errors
    run-clang-tidy -p <build> -quiet -warnings-as-errors='*' <files>
    ctest --preset gate --no-tests=error

`resolve_gate.sh <dir>` prints which commands a project uses. It walks the same first-match
ladder as writing-python, writing-rust and writing-typescript, through one shared
`gate_discovery.py`:
1. **Explicit.** A `[gate]` table in `cpp-conventions.toml`, at the project root or a parent up
   to the git root. It names the commands, a `makefile` or `justfile`, or the three presets
   `configure_preset`, `build_preset` and `test_preset` together.
2. **Known runners**, in this order: a `Makefile` with `lint` and `test` targets, a `justfile`,
   mise tasks, a `Taskfile.yml`, then CMake presets that are all named `gate`. A root `Makefile`
   that begins with `# CMAKE generated file` is skipped. A bare `format` or `fmt` target is never
   the format check, because it usually rewrites files; only check-style names count.
3. **Evidence of a custom setup.** Executable `scripts/`, `bin/` or `tools/` files named like
   `lint` or `test`. CI files and README commands are only `candidate:` lines, with
   `note: the local gate may differ from CI`. Nothing from them is ever run.
4. **Generic defaults**, always with `note: no project gate found; using defaults`: a `clang++`
   configure that exports `compile_commands.json`, the build, `run-clang-tidy`, and `ctest`.

The resolver prints three roles. `format` is the clang-format check. `lint` is configure, build
and tidy, joined with `&&`. `test` is the project's test command; the resolver's own generated
`ctest` lines always carry `--no-tests=error`, because plain `ctest` exits 0 when it finds no
tests. When the choice is unclear it prints `candidate:` lines, an `ask:` line and no commands:
ask the owner, or add `[gate]` to `cpp-conventions.toml`. When a runner was skipped or the
resolver asks, tell the user the repo's own commands were not used.

Every run also prints one `config:` line saying what governed it:

    config: gate=<source> tidy=<files|shipped> format=<path|none> std=<NN|mixed|unset> exceptions=<allowed|forbidden|unknown> overrides=<n>

Rules the resolver follows for CMake:
- Preset names are read from `CMakePresets.json`, never guessed. Workflow presets are not used,
  because they can skip the format and tidy steps.
- The tidy build is configured with `clang++`. clang-tidy fails on a database written by GCC
  that holds GCC-only options that are not warnings, such as `-fconcepts-diagnostics-depth=2`.
- With no `.clang-format`, the format step is skipped with a note. The gate never reflows code
  with LLVM defaults.
- The `gate` preset builds `RelWithDebInfo`, because three of the measured catches need
  optimization on.

The gate runs one pinned compiler. A project that supports both GCC and Clang runs the second
compiler in CI, because the two flag different defects.

### Strict configuration shipped with the skill
Five files are a starting point for a project that has none of its own. A project's own files
win. Every shipped file carries a header saying it is a shipped default.
- **`strict-tidy.yaml`**: a `.clang-tidy` baseline with `WarningsAsErrors: '*'`, a
  `HeaderFilterRegex` of `'.*'`, and 38 subtracted checks, each with a measured reason.
- **`strict-warnings.cmake`**: an INTERFACE target with the GCC, Clang and MSVC warning sets,
  linked PRIVATE to the project's own targets so consumers never inherit the flags.
- **`strict-presets.json`**: the `dev`, `gate`, `asan-ubsan`, `asan-ubsan-o0` and `tsan` presets.
  Only `gate` sets `CMAKE_COMPILE_WARNING_AS_ERROR`.
- **`example.clang-format`**: the style the doc-example harness uses, and a sample for a new
  project.
- **`check_suppressions.sh`**: checks suppression rules 1 to 4 in §4.

Never put `-Werror` in a shipped file or a project's `CMakeLists.txt`: a new compiler release
would break every downstream build. The `gate` preset turns warnings into errors instead.
Never set `CMAKE_CXX_CLANG_TIDY`, because it runs tidy inside every compile.

### Hooks (opt-in)
PostToolUse may run after file writes and edits when the local marker
`.claude/writing-cpp-gate.local` is present (gitignored). Create that empty file to enable;
refuse if the marker is git-tracked. The marker stays until you remove it.

When enabled, the hook runs `clang-format -i --fallback-style=none` on the one touched file, then
calls `resolve_gate.sh --run` for the tidy check. It reports findings without fixing them.
**Re-read the file** after the hook ran the formatter. A `.h` file counts as C++ only when
`compile_commands.json` compiles it as C++ or a sibling `.cpp`, `.cc` or `.cxx` file exists.

**Stop** first requires an edit to an existing C++ file from the same host, repo and session. Only
then does it run the `lint:` line once, as an advisory. The post-edit hook never builds. Neither
hook runs `ctest`, and both stay silent when a check cannot run.

**Claude:** reads `hooks/hooks.json` directly.
**Codex:** the plugin-owned manifest selects `hooks/codex/hooks.json`. Its adapters map
`apply_patch` paths into the shared `post_edit` body and turn warnings into a top-level
`systemMessage`. Those appear in the UI only and are not completion evidence. After an install
or hook change, start a fresh session and approve the changed hooks in `/hooks`.
**Grok:** the Claude plugin `hooks/hooks.json` does **not** fire, because Grok loads no plugin
hook. Install a native global hook with `hooks/grok/install_grok_hooks.sh` →
`~/.grok/hooks/writing-cpp-gate.json`. Grok PostToolUse is passive, so the on-disk format change
is the reliable signal. Silence or exit 2 is unknown, not green; hooks never satisfy DONE.

## 2. Run it, tiered
clang-tidy is the slow step. A full run costs about three times the CPU of a clean build and
does not reuse the build cache. So scope tidy to touched files while iterating, and run the
whole tree before merge. This is the reverse of writing-python and the same as writing-rust.

| Tier | When | Steps | Measured cost |
| --- | --- | --- | --- |
| 1 | Every edit | Format check, incremental strict build, tidy on touched files, scoped `ctest` | About 0.5 s on the toy project |
| 2 | Before merge | Full `gate` build, whole-project tidy, full `ctest`, the `asan-ubsan` test build | About 20 s cold for the sanitizer build and tests; the rest unmeasured |
| 3 | Periodic | `tsan`, longer fuzzing, coverage | Not measured |

The sanitizer preset must use `-fno-sanitize-recover=undefined`, or UBSan reports and exits 0.
`asan-ubsan` builds at `-O1`. When a bug is suspected and that run is clean, use
`asan-ubsan-o0`: at `-O1` the sanitizers missed a double free, a returned local pointer and a
branch on an uninitialized value that `-O0` caught. TSan runs in its own build. Never set
`abort_on_error=1`. A clean sanitizer run is necessary but not sufficient, because C++ has no
MIRI.

## 3. Get ownership and lifetime right the first time
Lifetime and invalidation bugs compile clean under every static tool. A model gets these eight
traps wrong by default. `cpp-antipatterns.md` has a verified good and bad pair for each, with what
the tools catch:
1. Owning raw `new` and `delete`. Own with `std::unique_ptr` or a container.
2. `shared_ptr` by reflex, and smart pointers passed by value when ownership is not transferred.
   Use `unique_ptr` unless ownership is shared; a function that only uses an object takes `T&`
   or `const T&`.
3. Dangling `string_view`, `span`, and references to temporaries. A view stored in a member is
   caught by no static tool.
4. Use after move, and `std::move` on a const or in a return statement.
5. Special members and slicing. Follow the rule of zero; a class that declares one special
   member declares all five.
6. Iterator and reference invalidation by `push_back`, `erase` or `insert`. Only ASan and
   `_GLIBCXX_DEBUG` see it.
7. `auto` copies where `const auto&` was meant, including a copy that is then mutated.
8. Lambda captures that outlive their scope, including `[this]` in a detached thread. Never use
   `[&]` in a lambda that is returned, stored or sent to another thread.

## 4. Suppression policy
Five rules bind every line you write or change, and no project setting turns them off. Each says
plainly whether a tool enforces it. `check_suppressions.sh` enforces rules 1 to 4 as far as text
allows. Use `check_suppressions.sh --changed-since <rev>` so a project's old lines never fail.
It exits 0 clean, 1 with findings, and 2 when it cannot run, such as when `rg` is missing.
1. `NOLINT` names a real check, sits at the narrowest scope, and carries a reason after a colon:
   `// NOLINT(check-name): reason`. The script enforces the list, the reason and the check name.
   It cannot enforce scope, and it cannot tell that a valid alias name will not suppress. Copy
   the name from the diagnostic. clang-tidy itself accepts a bare `NOLINT` silently.
2. No `#pragma` diagnostic suppression in a header, because it leaks into every file that
   includes it. The script enforces this.
3. No `-Wno-` flag added to pass the gate. The script enforces this.
4. Every `reinterpret_cast`, `const_cast`, `memcpy` and placement `new` carries `// INVARIANT:`
   directly above it, naming what makes it safe. The script checks that the comment exists,
   never that it is right. Prefer `std::bit_cast`, `std::span` and containers, which need none.
5. No `catch (...)` that swallows. `bugprone-empty-catch` enforces the empty form only. An
   acceptable body rethrows, wraps with `std::throw_with_nested`, or translates at a boundary.

The rule text, the `NOLINTBEGIN` form for an enabled cast check, and the script's rule names are
in `cpp-antipatterns.md`.

## Behavior (judgment)
The gate is necessary and not sufficient. On the 48-defect corpus, strict warnings plus the tidy
baseline catch 40, the sanitizers add 5 more, and one defect, a manual `lock()` with an early
return that never unlocks, is caught by nothing. Review for these by hand:
1. A `const shared_ptr<T>&` or `const unique_ptr<T>&` parameter, or a `shared_ptr` where one
   owner exists.
2. `unique_ptr(other.get())`, which frees the object twice.
3. A `string_view` or `span` member or variable bound to a temporary.
4. `auto x = v.front(); x.mutate();` meant to edit the element.
5. A reference or iterator invalidated by `push_back`, `erase` or `insert`.
6. `map::operator[]` used as a read, which inserts.
7. Slicing through a container, `v.push_back(Derived{})`.
8. A `[this]` lambda or detached thread outliving its owner.
9. A by-value sink chosen over `const T&`.
10. Signed overflow, and unsigned wrap on `size_t` subtraction.
11. Float `==` where `-Wfloat-equal` is off.
12. `throw e;` inside a handler, which slices the exception to its static type. Use `throw;`.
13. A `catch (...)` that logs and swallows, such as `catch (...) { ++count; }`.
14. Error returns without `[[nodiscard]]`. The shipped tidy catches a discarded `std::error_code`
    or `std::expected` through `bugprone-unused-return-value`. It misses a discarded custom enum
    return, so put `[[nodiscard]]` on every function returning a project error type.
15. `*e` on an empty `expected`, which is undefined behavior. Check `has_value()` first.
16. A condition-variable wait without a predicate. Always write `cv.wait(lock, pred)`.
17. An `assert` guarding input, which a Release build with `NDEBUG` removes.
18. A bare, wildcard, mistyped or reasonless `NOLINT`, which the script covers and no tool does.
19. A quadratic scan where a lookup structure would do; a front erase of a `std::vector` in a
    loop; unbounded growth such as `std::string +=` in a loop without `reserve`, or a
    `shared_ptr` cycle.

Items 12, 13 and 15 are not caught by any tool here. Narrowing is weaker than Rust's `as` rule:
`static_cast` narrowing is silent by design, so use it only after the range is proven, and
otherwise use a checked conversion. (depth and worked examples → `cpp-antipatterns.md`.)

## 5. Discipline
- Re-run the EXACT failing gate step after each fix. Do not trust the first compiler output.
- Acceptance = the resolved gate (format, lint, `ctest --no-tests=error`) plus scoped tests on
  touched files. A green build alone is not DONE.
- Never edit a project's config, flags or presets to make the gate pass.

## 6. Project deltas (optional)
If the repo has `.cpp-conventions.md`, read it for project-specific deltas before DONE. The
machine-read half is `cpp-conventions.toml` at the repo root, with its `[gate]` and
`[[overrides]]` tables; `cpp-conventions.sample.md` is the template.

## When project rules override these standards
A project's own rules win over the standards in this skill, with one boundary. Author discipline
for code you write or change always applies. Tool configuration and language choices are the
project's.

| Always applies to code the agent writes or changes | Project may override |
| --- | --- |
| Suppression rules 1 to 5 | The gate commands and runner |
| The `// INVARIANT:` comment on casts, `memcpy` and placement `new` | The `.clang-tidy` and `.clang-format` files |
| The eight ownership and lifetime traps | The declared standard |
| No swallowed `catch (...)` | The exception policy |
| Never edit a project's config to make the gate pass | Naming and layout, through a named style guide |
| Report the configuration that governed the run | Whether a sanitizer tier exists |

**How the two classes meet.** An existing project pattern that breaks an always-applies rule,
such as a bare `NOLINT` or a `-Wno-` flag, is reported once as a note and left alone. Do not
rewrite it and do not copy it into new code. `check_suppressions.sh --changed-since <rev>` checks
only added lines, so old lines never fail. When a project choice is unsafe but allowed, such as
`using namespace std` in headers, follow the project, write the safe local form where you can,
and state the difference once in the report.

**Tidy configuration.** The resolver groups files by their nearest `.clang-tidy`. Files under a
project config run without `--config-file` and without a forced `-warnings-as-errors`, so the
project's own `WarningsAsErrors` decides the exit code. Only files with no config run with the
shipped `strict-tidy.yaml`. A tree can mix both, and `config:` lists every tidy file used. The
resolver prints `note: weak-gate:` when a project config omits `WarningsAsErrors`, enables
nothing, or disables a core group (`bugprone-*`, `clang-analyzer-*`, `cert-*`,
`cppcoreguidelines-*`), and when a preset sets `-w` or a `-Wno-` flag.

**Standard and exception policy.** The declared standard comes from the `-std=` in
`compile_commands.json`, printed as `std=mixed` when files disagree and `std=unset` with no
database. The C++20 floor applies to a new project only. A declared lower standard wins; see
`cpp-versions.md`. At C++23 return `std::expected`; below it use the project's own result type,
then `std::error_code`, then an optional with an error enum. A throw ban comes from
`-fno-exceptions` (reported as `exceptions=forbidden`), from `exceptions = "forbidden"` in
`[[overrides]]`, or from a named style guide. With none of these the policy is `unknown`: ask
before adding a throw, and return an error value meanwhile.

**Presets and CI.** For a preset project the resolver uses the presets named in the `[gate]`
table (`configure_preset`, `build_preset`, `test_preset`), then presets all named `gate`.
Otherwise it prints `candidate:` and `ask:` lines and no commands. It never reads CI; a CI file
is a `candidate:` line, and the local gate may differ from CI.

**Reporting.** The final report repeats the `config:` line, every `note:`, and each override
applied.

**The overrides table.** A project records a deliberate deviation in `cpp-conventions.toml` as an
`[[overrides]]` entry with `key`, `scope` (a path glob) and `reason`, plus `value` where the key
needs one. Allowed keys are `exceptions`, `std`, `style_guide`, `tidy_config`, `format_config`
and `sanitizer_tier`; any other key is an error. The owner writes this table; the agent reads it
and never writes it. The always-applies column cannot be overridden.

**Shipped files never become policy by accident.** Never copy a shipped file into a project
unasked. A project file byte-identical to a shipped one is reported as `shipped`, so a copied
default does not pass as a deliberate project choice.

## Which reference document covers what
(C++20 floor, C++23 and C++26 status, compiler and library support → `cpp-versions.md`.)
(exceptions, `std::expected`, `error_code`, assert, `noexcept` → `cpp-errors.md`.)
(threads, locks, atomics, coroutines, what TSan catches → `cpp-concurrency.md`.)
(defects the gate misses, the eight trap pairs, suppression rules → `cpp-antipatterns.md`.)
(GoogleTest, Catch2, `ctest` registration, sanitizer and fuzzing tiers → `cpp-testing.md`.)
(raw pointers, casts, `memcpy`, `extern "C"`, aliasing, `// INVARIANT:` → `cpp-interop.md`.)
(JSON and other formats, unknown keys, views into the input buffer → `cpp-serialization.md`.)
(CLI11, exit codes, stdout and stderr, `std::exit` → `cpp-cli.md`.)
(Asio, Beast, timeouts, shutdown, tracing → `cpp-services.md`.)
(headers, ODR, pimpl, ABI breaks, symbol visibility, semver → `cpp-api.md`.)
(target-based CMake, presets, the strict-warning target, packaging → `cpp-build.md`.)
(freestanding and `-fno-exceptions` work → `cpp-embedded.md`; not shipped yet.)
(turning the gate on in an existing tree → `cpp-brownfield.md`; not shipped yet.)

Every fenced `cpp` block in those documents opens with a marker line (`good`, `bad-gate`,
`bad-behavior` or `illustrative`) that the doc-example tests check. A `bad-gate` block names the
layer it fails. Keep the marker when copying or editing an example there.

## Lightweight review after the gate

Run the mandatory gate before review. Complete the format check, the strict build and tidy, and
scoped tests in that order, using the commands and scope already resolved above. Review never
replaces or weakens the gate.

Read `../../review-policy.json`. Skip review only when the evidence positively establishes a tiny
mechanical change.

Otherwise, dispatch one `adversarial-review-reviewer` with the changed paths, relevant tests and
references, gate results, and selected lenses. Always use the required lenses; add the optional
performance lens when relevant.
`adversarial-review-reviewer` belongs to the separate adversarial-review plugin. writing-cpp
does not ship or install it, so a standalone writing-cpp install uses the fallback below.

When the named profile is unavailable in a standalone writing-cpp install, use the fallback only
if the host supports a fresh isolated generic agent. Dispatch one fresh generic agent per reviewer
with this complete neutral contract inline: "Read-only. Use the supplied changed paths, relevant
tests and references, gate results, and selected lenses only. Return only punchlist entries, each
exactly `- [high|medium|low] path:line — Problem. Fix: required fix.`, or return exactly
`No actionable findings.`
Group each root cause once. Use the shortest wording that preserves the finding. Include no praise,
metadata, or reasoning. Include no extra prose. Do not edit."

Use a second reviewer only for a cross-component change, a public API change, or a persistence
migration. Use more than two reviewers only on an explicit user request. The parent merges
duplicate findings and confirms every current path:line before acting.

Fix accepted findings only within the existing edit authorization. A review-only request does not
authorize edits. After code changes, rerun the exact gate and request a focused recheck of each
material fix. A high-severity finding blocks completion until it is fixed or rejected with
evidence. Only an explicit human request can activate `security-adversarial-review`.

If neither the named profile nor a fresh isolated generic agent is available when review is
required, mark the review incomplete.

## Dispatching C++ to a subagent
A subagent runs in its own context and MAY NOT apply this skill, so never rely on it. A subagent
that does invoke the skill still may not RUN the gate. The gate is the guarantee:
- **Always:** run the gate on the subagent's output before accepting it.
  `skills/writing-cpp/resolve_gate.sh --run <dir>` is the read-only backstop. Reject output that
  added a suppression or edited a `.clang-tidy`, `.clang-format`, preset or flag to pass, and run
  `check_suppressions.sh --changed-since <rev>` on it. `--run` alone is not DONE when the project
  gate differs; DONE still needs the resolved gate (§1) plus scoped tests. Hooks never satisfy
  DONE.
- **Claude (plugin installed):** dispatch the `cpp-implementer` agent
  (`agents/cpp-implementer.md`). It carries these conventions and runs the gate. Use
  `cpp-reviewer` to check the result. The marketplace install vendors both into the plugin.
- **Codex (plugin installed):** Codex custom agents are TOML in `~/.codex/agents/`, in the
  personal scope only; Codex never reads a project's `.codex/agents/`. The plugin's
  `hooks/codex/install_codex_hooks.sh` copies `agents/cpp-implementer.toml` and
  `agents/cpp-reviewer.toml` there (`codex plugin add` does not), and `spawn_agent` targets
  them by name. Both pin `model = "gpt-5.6-terra"` and `model_reasoning_effort = "high"`, the mid
  tier matching the Claude agents' `model: sonnet`. Without the pin a subagent inherits the
  session flagship, and a model without an explicit effort falls back to its default. If a CLI
  regression drops a custom agent to a generic one, paste this into the spawn prompt: "Own with
  `unique_ptr` or a container, never raw `new`; never store a `string_view` or `span` past its
  owner; no `[&]` or `[this]` in a lambda that outlives its scope; every `NOLINT` names a check
  and a reason; every cast, `memcpy` and placement `new` carries `// INVARIANT:`; no swallowing
  `catch (...)`; never edit the project's config to pass; then run the format check, the strict
  build, clang-tidy and `ctest --no-tests=error` on what you touched."
