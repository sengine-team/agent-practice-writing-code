---
name: writing-cpp
description: >
  Use when writing or editing C++ under a clang-format, strict-warning, clang-tidy and ctest
  gate. Positive: implementing or changing C++, fixing compiler warnings or clang-tidy
  findings, sanitizer failures, CMake or ctest setup, running the mandatory gate.
  Negative: pure C, markdown or docs with no C++, non-C++ languages, unrelated tooling,
  prose-only readability work (use write-readably / edit-for-readability).
---

# Writing C++

Conventions are enforced by compilers, clang-tidy, `strict-ast.query`, `check_suppressions.sh`, and sanitizers. Project settings win except always-applies author discipline below.

**DONE** = resolved gate (`format`, `lint` [configure, strict warnings as errors, clang-tidy, `check_suppressions.sh`, `strict-ast.query`], and `test` [`ctest --no-tests=error`]) + scoped tests; a green build or `ctest` alone is not DONE. `resolve_gate.sh --run <dir> [file...]` is the read-only backstop (exit 0 clean, 1 failed, 2 could not run; not sufficient for DONE when the project gate differs); `--full <dir>` runs the full gate and tests. Hooks (opt-in via gitignored `.claude/writing-cpp-gate.local`, refused if tracked) are advisory only; silence is unknown, never DONE.

## 1. Resolve the gate

Four gate steps in order:

```sh
clang-format --dry-run -Werror <files>
cmake --build --preset gate
run-clang-tidy -p <build> -quiet -warnings-as-errors='*' <files>
ctest --preset gate --no-tests=error
```

Run `resolve_gate.sh <dir>` first; it resolves `cpp-conventions.toml`, project runners, CMake `gate` presets, custom scripts, or defaults, printing `format`, `lint`, `test`, `suppressions`, and one `config:` summary line. Report `config:`, every `note:` (including `note: weak-gate:`), and applied overrides; if `candidate:`/`ask:` stops resolution, tell the user the repo's commands were not used.

Prohibitions: never put `-Werror` in shipped files or `CMakeLists.txt` (use the `gate` preset), never set `CMAKE_CXX_CLANG_TIDY`, and never edit project config, flags, or presets to pass the gate. Read `.cpp-conventions.md` and `cpp-conventions.toml` ([cpp-conventions.sample.md](cpp-conventions.sample.md)) before DONE. Shipped baselines and full project-override rules: [references/gate-and-overrides.md](references/gate-and-overrides.md).

## 2. Run it, tiered

Scope clang-tidy to touched files while iterating; run whole-tree before merge:

- **Tier 1 (every edit):** format check, incremental build, touched tidy + suppressions + AST, scoped `ctest`.
- **Tier 2 (before merge):** full `gate` build, whole-tree tidy + suppressions + AST, full `ctest`, `asan-ubsan`.
- **Tier 3 (periodic):** `tsan`, longer fuzzing, coverage.

Sanitizer presets must pass `-fno-sanitize-recover=undefined` (never `abort_on_error=1`). Use `asan-ubsan-o0` when debugging suspected UB; run `tsan` separately; sanitizers are necessary, not sufficient (no MIRI). Re-run the exact failing step after each fix. For deterministic performance tests on scanners/collectors/services, use `performance-budgets` (`agent-practice-perf`).

## 3. Get ownership and lifetime right the first time

Clang 23 `-Wlifetime-safety-all` catches local dangling views, not cross-function lifetimes or invalidation ([cpp-antipatterns.md](cpp-antipatterns.md)):

1. Owning raw `new` and `delete` — own with `std::unique_ptr` or a container.
2. `shared_ptr` by reflex, or smart pointers by value without ownership transfer — take `T&` / `const T&`.
3. Dangling `string_view`, `span`, or references to temporaries (especially in members).
4. Use after move, and `std::move` on `const` or in `return`.
5. Special members and slicing — Rule of zero, or declare all five.
6. Iterator and reference invalidation by `push_back`, `erase`, or `insert`.
7. `auto` copies where `const auto&` was meant.
8. Lambda captures (`[this]`, `[&]`) that outlive their scope across callbacks or threads.

## 4. Suppression policy and judgment

Five always-applies author rules (`check_suppressions.sh --changed-since <rev>` enforces 1 to 4):

1. `// NOLINT(check-name): reason` with exact check name at narrowest scope (never bare `NOLINT`).
2. No `#pragma` diagnostic suppression in a header.
3. No `-Wno-` flag added to pass the gate.
4. Every `reinterpret_cast`, `const_cast`, `memcpy`, and placement `new` carries `// INVARIANT:` directly above it.
5. No `catch (...)` that swallows (`bugprone-empty-catch` + `swallowing-catch-all` enforce rethrow/wrap/capture/translate).

Hand-check judgment-only defects (lifetime/invalidation, `static_cast` narrowing, `[[nodiscard]]` on custom enums, empty `std::expected` deref, `assert` on external input, quadratic scans): [references/gate-and-overrides.md](references/gate-and-overrides.md).

## Load only the needed reference

- Shipped baselines, project-override table, judgment checklist: [references/gate-and-overrides.md](references/gate-and-overrides.md)
- Opt-in hooks and subagent host setup: [references/hooks-and-subagents.md](references/hooks-and-subagents.md)
- Standards/floor: [cpp-versions.md](cpp-versions.md) | Errors: [cpp-errors.md](cpp-errors.md) | Concurrency: [cpp-concurrency.md](cpp-concurrency.md)
- Antipatterns: [cpp-antipatterns.md](cpp-antipatterns.md) | Testing: [cpp-testing.md](cpp-testing.md) | Interop/casts: [cpp-interop.md](cpp-interop.md)
- Serialization: [cpp-serialization.md](cpp-serialization.md) | CLI: [cpp-cli.md](cpp-cli.md) | Services: [cpp-services.md](cpp-services.md)
- API/ABI: [cpp-api.md](cpp-api.md) | CMake/build: [cpp-build.md](cpp-build.md)
- Planned (not shipped yet): `cpp-embedded.md`, `cpp-brownfield.md`

Keep opening markers (`good`, `bad-gate`, `bad-behavior`, `illustrative`) on every fenced `cpp` block in reference docs.

## Review and subagent dispatch

After the mandatory gate, read [../../review-policy.json](../../review-policy.json). Skip review only for a positively established tiny mechanical change; otherwise review via `local-code-review` or `cpp-reviewer` (1 reviewer default, max 2 unasked). High-severity findings block completion; re-run the exact gate after fixes.

Treat delegated `cpp-implementer` output as unverified: rerun the resolved gate + scoped tests (`resolve_gate.sh --run <dir>` and `check_suppressions.sh --changed-since <rev>`). Host setup (Claude and Codex `~/.codex/agents/` personal scope only): [references/hooks-and-subagents.md](references/hooks-and-subagents.md).
