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

Conventions are ENFORCED by compilers, clang-tidy, `strict-ast.query`, `check_suppressions.sh` and
sanitizers, not memorized. Resolve the gate, run it on what you touched, fix what it reports.

Save tokens three ways: get ownership and lifetime right the FIRST time (§3), suppress rarely
(§4), and review by hand only for the defects no tool sees (Behavior). Project settings win,
except the always-applies author discipline below.

**Oracle / DONE (precedence):**
- **DONE** = the resolved gate (§1) plus scoped tests on what you touched: `format`, `lint`
  (configure, strict warnings as errors, clang-tidy, `check_suppressions.sh`, `strict-ast.query`),
  and `test` (`ctest --no-tests=error`). A green build or `ctest` alone is not DONE.
- **`resolve_gate.sh --run <dir> [file...]`** = read-only backstop: runs clang-format check,
  `check_suppressions.sh`, clang-tidy, and `strict-ast.query` on named files or all tracked C++
  files. Never builds or runs tests. Exit 0 clean, 1 failed, 2 could not run (missing
  `compile_commands.json` or tool). It is not sufficient for DONE when the project gate differs.
- **`resolve_gate.sh --full <dir>`** runs `format`, `lint`, suppressions, AST checks, and `test`.
- **Hooks** = advisory only; they never satisfy DONE. Hook silence is unknown, not green.

## 1. Resolve the gate (first match wins)
The gate runs four steps in order:

    clang-format --dry-run -Werror <files>
    cmake --build --preset gate            # strict warnings as errors
    run-clang-tidy -p <build> -quiet -warnings-as-errors='*' <files>
    ctest --preset gate --no-tests=error

`resolve_gate.sh <dir>` resolves commands via the shared `gate_discovery.py` ladder:
1. **Explicit:** `[gate]` in `cpp-conventions.toml` (project root or ancestor to git root):
   commands, a `makefile`/`justfile`, or `configure_preset` + `build_preset` + `test_preset`.
2. **Known runners:** `Makefile` (`lint` + `test`; `# CMAKE generated file` skipped), `justfile`,
   mise tasks, `Taskfile.yml`, then CMake presets all named `gate`. Bare `format`/`fmt` targets
   are skipped (they rewrite); only check-style targets count.
3. **Custom evidence:** executable `scripts/`, `bin/` or `tools/` lint/test scripts. CI files and
   README commands emit `candidate:` lines only, with `note: the local gate may differ from CI`,
   and are never run.
4. **Generic defaults** (`note: no project gate found; using defaults`): `clang++` configure
   exporting `compile_commands.json` (with `-Wlifetime-safety-all` on Clang 23+), build,
   `run-clang-tidy`, `check_suppressions.sh`, `strict-ast.query`, and `ctest --no-tests=error`.

Printed roles: `format`, `lint`, `test`, and `suppressions`. Unclear choices print `candidate:`
and `ask:` lines and no commands: ask the owner or add `[gate]` to `cpp-conventions.toml`, and
tell the user the repo's commands were not used. Every run prints one `config:` line:

    config: gate=<source> tidy=<files|shipped> format=<path|none> std=<NN|mixed|unset> exceptions=<allowed|forbidden|unknown> overrides=<n>

CMake rules: read presets from `CMakePresets.json` (never guess; skip workflow presets); configure
tidy with `clang++` (GCC databases carry non-warning GCC flags that break clang-tidy); skip format
with a note when `.clang-format` is absent (never reflow with LLVM defaults); build `gate` as
`RelWithDebInfo`. The gate runs one pinned compiler. A project supporting both GCC and Clang runs
the second compiler in CI.

### Strict configuration shipped with the skill
Six files provide a starting baseline (project files win; each file carries a shipped-default
header):
- **`strict-tidy.yaml`**: `WarningsAsErrors: '*'`, `HeaderFilterRegex: '.*'`,
  `openmp-exception-escape`, `bugprone-unsafe-functions.CustomFunctions` (`mutex::lock`/`unlock`,
  `thread::detach`, `std::exit`), `performance-inefficient-string-concatenation.StrictMode: true`,
  `bugprone-empty-catch.IgnoreCatchWithKeywords: ''`, and 38 measured subtractions.
- **`strict-warnings.cmake`**: INTERFACE target with GCC, Clang (including `-Wlifetime-safety-all`
  on Clang 23+), and MSVC warnings, linked PRIVATE so consumers never inherit them.
- **`strict-presets.json`**: `dev`, `gate`, `asan-ubsan`, `asan-ubsan-o0`, `tsan`. Only `gate`
  sets `CMAKE_COMPILE_WARNING_AS_ERROR`.
- **`strict-ast.query`** + **`cpp_ast.py`**: 9 verified 0-FP `clang-query` rules (`const` smart
  pointer ref, `throw e;` slicing, `cv.wait` without predicate, `extern "C"` without `noexcept`,
  `smart_ptr(x.get())`, swallowing `catch (...)`, container `push_back` slicing, `map::operator[]`
  read, `vector::erase(begin)` in a loop).
- **`example.clang-format`**: sample style for new projects and doc examples.
- **`check_suppressions.sh`**: enforces suppression rules 1 to 4 (§4); wired into
  `resolve_gate.sh` and hooks.

Never put `-Werror` in shipped files or `CMakeLists.txt` (use the `gate` preset).
Never set `CMAKE_CXX_CLANG_TIDY`.

### Hooks (opt-in)
Create gitignored `.claude/writing-cpp-gate.local` to opt in; hooks refuse if tracked.
PostToolUse runs `clang-format -i --fallback-style=none` on the touched C++ file (`.h` only when
compiled as C++ or beside `.cpp`/`.cc`/`.cxx`), then `resolve_gate.sh --run` (tidy, suppressions,
AST rules) as advisory. **Re-read the file** if formatted. **Stop** fires once per session after a
C++ edit and runs `lint:` plus `check_suppressions.sh --changed-since HEAD` as advisory. Hooks
never run `ctest` and stay silent when a check cannot run.

- **Claude:** reads `hooks/hooks.json`.
- **Codex:** selects `hooks/codex/hooks.json`; outputs UI-only `systemMessage`. Restart session
  and approve changed hooks in `/hooks`.
- **Grok:** install global `~/.grok/hooks/writing-cpp-gate.json` via
  `hooks/grok/install_grok_hooks.sh`. PostToolUse is passive; silence or exit 2 is unknown, not
  green; hooks never satisfy DONE.

## 2. Run it, tiered
clang-tidy is the slow step (~3x a clean build, no cache reuse): scope to touched files while
iterating, run whole-tree before merge.

| Tier | When | Steps | Measured cost |
| --- | --- | --- | --- |
| 1 | Every edit | Format check, incremental build, touched tidy + suppressions + AST, scoped `ctest` | ~0.5 s on toy project |
| 2 | Before merge | Full `gate` build, whole-tree tidy + suppressions + AST, full `ctest`, `asan-ubsan` | ~20 s cold sanitizer |
| 3 | Periodic | `tsan`, longer fuzzing, coverage | Unmeasured |

Sanitizer presets must pass `-fno-sanitize-recover=undefined` (never `abort_on_error=1`).
`asan-ubsan` builds at `-O1`; use `asan-ubsan-o0` when debugging suspected UB (`-O1` missed a
double free, returned local pointer, and uninitialized branch that `-O0` caught). Run `tsan` in
its own build. Sanitizers are necessary, not sufficient (C++ has no MIRI).

## 3. Get ownership and lifetime right the first time
Clang 23 `-Wlifetime-safety-all` catches local dangling views, but cross-function lifetimes and
invalidation still compile clean. Avoid these eight traps (pairs in `cpp-antipatterns.md`):
1. Owning raw `new` and `delete`. Own with `std::unique_ptr` or a container.
2. `shared_ptr` by reflex, and smart pointers passed by value without ownership transfer. Take
   `T&` or `const T&` for non-owning use.
3. Dangling `string_view`, `span`, and references to temporaries, especially stored in a member.
4. Use after move, and `std::move` on a const or in a return statement.
5. Special members and slicing. Rule of zero; declare one special member and declare all five.
6. Iterator and reference invalidation by `push_back`, `erase` or `insert` (ASan / `_GLIBCXX_DEBUG`).
7. `auto` copies where `const auto&` was meant, including a mutated copy.
8. Lambda captures that outlive their scope (`[this]` in a detached thread; no `[&]` when
   returned, stored or sent across threads).

## 4. Suppression policy
Five rules bind every line you write or change; no project setting disables them.
`check_suppressions.sh --changed-since <rev>` (wired into `resolve_gate.sh` and hooks) enforces
rules 1 to 4 (exit 0 clean, 1 findings, 2 cannot run):
1. `NOLINT` names a real check, sits at the narrowest scope, and gives a reason:
   `// NOLINT(check-name): reason`. Copy the diagnostic name (a valid alias passes text checks but
   fails to suppress). clang-tidy accepts bare `NOLINT` silently.
2. No `#pragma` diagnostic suppression in a header.
3. No `-Wno-` flag added to pass the gate.
4. Every `reinterpret_cast`, `const_cast`, `memcpy` and placement `new` carries `// INVARIANT:`
   directly above it naming why it is safe (prefer `std::bit_cast`, `std::span`, containers).
5. No `catch (...)` that swallows: `bugprone-empty-catch` (no keyword loophole) and
   `swallowing-catch-all` enforce rethrowing, wrapping (`std::throw_with_nested`), capturing
   (`std::current_exception`), or translating at a boundary.

Rule details and `NOLINTBEGIN` syntax live in `cpp-antipatterns.md`.

## Behavior (judgment)
The deterministic gate (strict warnings + Clang 23 `-Wlifetime-safety-all` + `strict-tidy.yaml` +
`strict-ast.query` + `check_suppressions.sh`) now enforces manual `mutex::lock`/`unlock`,
`thread::detach`, `std::exit`, empty/swallowing `catch (...)`, `const smart_ptr&`,
`smart_ptr(x.get())`, `throw e;` slicing, `cv.wait` without predicate, `extern "C"` without
`noexcept`, container `push_back` slicing, `map::operator[]` reads, and `vector::erase(begin)` in
loops. Review by hand for what remains judgment-only:
1. `shared_ptr` where a single owner (`unique_ptr`) suffices, and `shared_ptr` reference cycles.
2. A `string_view` or `span` stored as a class member past its owner's lifetime.
3. `auto x = v.front(); x.mutate();` meant to edit in place, or a by-value sink chosen over
   `const T&`.
4. Reference or iterator invalidation by `push_back`, `erase` or `insert`.
5. A `[this]` or `[&]` lambda outliving its owner across callbacks or threads.
6. Signed overflow, unsigned wrap on `size_t` subtraction, and float `==` where `-Wfloat-equal`
   is off.
7. `static_cast` narrowing (silent by design; prove range first or use a checked conversion).
8. Error returns without `[[nodiscard]]` on custom enum types (`bugprone-unused-return-value`
   covers `std::error_code` and `std::expected`, not custom enums).
9. `*e` on an empty `std::expected` (UB; check `has_value()` first).
10. An `assert` guarding external input (stripped under `NDEBUG`).
11. A quadratic scan where a lookup structure belongs, or unbounded growth (`std::string +=` in a
    loop without `reserve`).

(Worked examples → `cpp-antipatterns.md`.)

## Deterministic performance tests

For applicable scanners, collectors and services, use seeded fixtures and instrumented work
counts. Count file opens, stats, bytes actually read and parses. Prove that the instrumentation
covers each path. Assert correct output at each scale.

After warmup, unchanged scans must read and parse no content. A one-file change must process that
file once, without unrelated content work. Test new files, deletions and invalidation separately.
Content processing must scale with changed input. Metadata listings and stats may remain O(N).

Count SQLite queries for named operations. Check that identified hot lookups use an index with
version-robust, query-specific plan checks.

Evaluate DHAT for allocation bounds and Callgrind for instruction counts. Lock the workload and
toolchain. Verify coverage and calibrate stable bounds with headroom. Record an inapplicable
metric and an applicable substitute. Prove a working pilot before requiring these checks in CI.
Fail clearly if an adopted required tool is missing. Keep wall-clock timing advisory, not a flaky
CI gate. Coordinate project-specific checks and evidence with
`agent-practice-builds:strict-cpp-checks`.

## 5. Discipline
- Re-run the EXACT failing gate step after each fix; never trust the first compiler output alone.
- DONE = resolved gate (format, lint, suppressions, AST, `ctest --no-tests=error`) + scoped tests.
- Never edit a project's config, flags or presets to pass the gate.

## 6. Project deltas (optional)
Read `.cpp-conventions.md` (human) and `cpp-conventions.toml` (`[gate]` and `[[overrides]]`;
template in `cpp-conventions.sample.md`) before DONE.

## When project rules override these standards
Project rules win with one boundary: author discipline always applies; tool configuration and
language choices belong to the project.

| Always applies to code the agent writes or changes | Project may override |
| --- | --- |
| Suppression rules 1 to 5 | The gate commands and runner |
| The `// INVARIANT:` comment on casts, `memcpy` and placement `new` | The `.clang-tidy` and `.clang-format` files |
| The eight ownership and lifetime traps | The declared standard |
| No swallowed `catch (...)` | The exception policy |
| Never edit a project's config to make the gate pass | Naming and layout, through a named style guide |
| Report the configuration that governed the run | Whether a sanitizer tier exists |

**Existing violations:** report an existing bare `NOLINT` or `-Wno-` once as a note and leave it
alone; never copy it into new code (`check_suppressions.sh --changed-since <rev>` checks added
lines only). For allowed unsafe project choices (e.g. `using namespace std` in headers), follow
the project, stay safe locally, and note the difference once.

**Tidy configuration:** files under a project `.clang-tidy` run without `--config-file` and
without forced `-warnings-as-errors`, letting the project's `WarningsAsErrors` decide exit code.
Files with no config use `strict-tidy.yaml`. `config:` lists all tidy files used; `note: weak-gate:`
flags missing `WarningsAsErrors`, empty checks, disabled core groups (`bugprone-*`,
`clang-analyzer-*`, `cert-*`, `cppcoreguidelines-*`), or presets setting `-w`/`-Wno-`.

**Standard and exceptions:** `-std=` comes from `compile_commands.json` (`std=mixed` if files
disagree, `std=unset` with no database). The C++20 floor applies to new projects only; a declared
lower standard wins (`cpp-versions.md`). At C++23 return `std::expected`; below it use the project
result type, `std::error_code`, or optional + error enum. Throw bans come from `-fno-exceptions`
(`exceptions=forbidden`), `[[overrides]]`, or a style guide; when `unknown`, ask before throwing.

**Presets, CI and reporting:** preset projects use `[gate]` (`configure_preset`, `build_preset`,
`test_preset`) or all-`gate` presets, else emit `candidate:`/`ask:` and no commands. CI files are
`candidate:` lines only. Final reports repeat `config:`, every `note:`, and applied overrides.

**Overrides and shipped copies:** `[[overrides]]` entries require `key`, `scope`, `reason` (plus
`value` if needed); allowed keys are `exceptions`, `std`, `style_guide`, `tidy_config`,
`format_config`, `sanitizer_tier`. The owner writes this table; the agent never writes it. Never
copy shipped files into a project unasked; a byte-identical copy is reported as `shipped`.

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

Keep the opening marker (`good`, `bad-gate`, `bad-behavior`, `illustrative`) on every fenced `cpp`
block when editing reference docs.

## Lightweight review after the gate
Run the mandatory gate before review; review never replaces or weakens the gate. Read
`../../review-policy.json`; skip review only when evidence positively establishes a tiny
mechanical change.

Otherwise dispatch one `adversarial-review-reviewer` (from the separate adversarial-review plugin)
with changed paths, relevant tests and references, gate results, and required lenses (add optional
performance lens when relevant). In a standalone install without that profile, dispatch one fresh
isolated generic agent with this inline contract: "Read-only. Use the supplied changed paths,
relevant tests and references, gate results, and selected lenses only. Return only punchlist
entries, each exactly `- [high|medium|low] path:line — Problem. Fix: required fix.`, or return
exactly `No actionable findings.` Group each root cause once. Use the shortest wording that
preserves the finding. Include no praise, metadata, or reasoning. Include no extra prose. Do not
edit."

Use a second reviewer only for cross-component changes, public API changes, or persistence
migrations; more than two only on explicit user request. Confirm every `path:line` before acting,
fix accepted findings within edit authorization, rerun the exact gate, and request a focused
recheck. High-severity findings block completion unless fixed or rejected with evidence. Only an
explicit human request activates `security-adversarial-review`. Mark review incomplete if neither
profile nor fresh generic agent is available.

## Dispatching C++ to a subagent
Never trust a subagent to apply this skill or run the gate:
- **Always:** run the resolved gate (§1) + scoped tests on subagent output
  (`skills/writing-cpp/resolve_gate.sh --run <dir>` is the read-only backstop; `--run` alone is
  not DONE when the project gate differs; hooks never satisfy DONE). Reject added suppressions or
  config edits; `check_suppressions.sh --changed-since <rev>` verifies added lines.
- **Claude:** dispatch `cpp-implementer` (`agents/cpp-implementer.md`) and review with
  `cpp-reviewer`.
- **Codex:** custom agents live in `~/.codex/agents/` (personal scope only);
  `hooks/codex/install_codex_hooks.sh` installs `cpp-implementer.toml` and `cpp-reviewer.toml`
  (pinned to `model = "gpt-5.6-terra"`, `model_reasoning_effort = "high"`), invoked via
  `spawn_agent`. If a CLI regression drops to a generic agent, paste: "Own with `unique_ptr` or a
  container, never raw `new`; never store a `string_view`/`span` past its owner; no escaping
  `[&]`/`[this]` lambdas; every `NOLINT` names a check and reason; every cast/`memcpy`/placement
  `new` carries `// INVARIANT:`; no swallowing `catch (...)`; never edit project config to pass;
  run format, strict build, clang-tidy, suppressions, AST checks, and `ctest --no-tests=error`."
