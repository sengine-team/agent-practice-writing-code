<!-- Shipped default from the writing-cpp plugin: a sample to copy, not a file the skill reads. -->
# C++ conventions — <project>

Read by the `writing-cpp` skill on invocation. Project deltas only; the gate-resolution order,
the strict tidy and warning defaults, the sanitizer tiers and the suppression policy live in the
plugin. The machine-read half of this file is `cpp-conventions.toml` at the repo root.

## Gate
- <How this repo runs the gate. The skill looks, in order, for a `[gate]` table in
  `cpp-conventions.toml` (the way to name your commands outright), then a Makefile, justfile, mise
  tasks or Taskfile with lint and test, then the CMake presets in `CMakePresets.json`, then a
  clearly named script under `scripts/`, `bin/` or `tools/`, and finally it falls back to its
  generic defaults (a strict-warning build, `run-clang-tidy` with the shipped baseline, `ctest`)
  and says so. To be explicit, put this beside the root `CMakeLists.txt`:

      [gate]
      format = "./ci/format"
      lint = "./ci/lint"
      test = "./ci/test"

  Or name the three CMake presets, all three together:

      [gate]
      configure_preset = "gate"
      build_preset = "gate"
      test_preset = "gate"

  The `gate` preset in the shipped `strict-presets.json` is the one that turns warnings into
  errors; no other preset does.>
- Scoped checks during iteration: `clang-format -i` on touched files, the incremental build with
  strict warnings, `clang-tidy -p build/gate <touched .cpp>`, then the touched tests. Whole-project
  `run-clang-tidy` is reserved for before merge.
- DONE = this project's print-mode gate + scoped tests on what you touched. Format check +
  warnings-as-errors build + clang-tidy + `ctest --no-tests=error`; a green build alone is not
  DONE. `resolve_gate.sh --run` is a uniform backstop only, not sufficient alone for DONE when
  the project gate differs; hooks are advisory and never satisfy DONE.
- Sanitizer tier: <`asan-ubsan` before merge, `tsan` for threaded code, or the CI job that runs
  them.>

## Project rules that override the shipped standards
The gate follows a project's own `.clang-tidy` and `.clang-format` and says so. For a rule the
resolver cannot infer from those files, add an `[[overrides]]` table to `cpp-conventions.toml`.
Each entry needs `key`, `scope` (a path glob where `**` crosses directories) and `reason`; `value`
is optional except where noted. Allowed keys: `exceptions` (`allowed` or `forbidden`), `std`,
`style_guide`, `tidy_config` and `format_config` (both need `value` naming an existing file),
`sanitizer_tier`. Rules that always apply, such as the suppression policy, cannot be overridden.

    [[overrides]]
    key = "exceptions"
    value = "forbidden"
    scope = "src/engine/**"
    reason = "the engine builds with -fno-exceptions"

    [[overrides]]
    key = "tidy_config"
    value = "config/engine.clang-tidy"
    scope = "src/engine/**"
    reason = "the engine keeps its own tidy profile"

A top-level `style_guide = "google"` also tells the skill the project bans exceptions.

## Deltas the resolver can't infer
- Language standard: `<C++20 or C++23, if the project pins one>` — the skill assumes a C++20
  floor otherwise.
- Compilers: `<the one the gate pins, and the second one CI runs>`. The gate runs one compiler;
  gcc and clang flag different defects.
- Local suppressions the project has accepted: <list each `NOLINT(check): reason` pattern that is
  deliberate, or delete this line.>
- <Project-specific budgets or scripts, such as a fuzz run or an ABI check — or delete this
  line.>
