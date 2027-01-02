# Writing C++: Gate Baselines, Project Overrides, and Judgment Rules

## CMake and compiler rules

Read presets from `CMakePresets.json` (never guess; skip workflow presets). Configure clang-tidy with `clang++` (GCC compile databases carry non-warning GCC flags that break clang-tidy). Skip formatting with a note when `.clang-format` is absent (never reflow with LLVM defaults). Build `gate` as `RelWithDebInfo`. The local gate runs one pinned compiler; a project supporting both GCC and Clang runs the second compiler in CI.

## Strict configuration shipped with the skill

Six files provide a starting baseline (project files win; each file carries a shipped-default header):

- **`strict-tidy.yaml`**: `WarningsAsErrors: '*'`, `HeaderFilterRegex: '.*'`, `openmp-exception-escape`, `bugprone-unsafe-functions.CustomFunctions` (`mutex::lock`/`unlock`, `thread::detach`, `std::exit`), `performance-inefficient-string-concatenation.StrictMode: true`, `bugprone-empty-catch.IgnoreCatchWithKeywords: ''`, and 38 measured subtractions.
- **`strict-warnings.cmake`**: INTERFACE target with GCC, Clang (including `-Wlifetime-safety-all` on Clang 23+), and MSVC warnings, linked PRIVATE so consumers never inherit them.
- **`strict-presets.json`**: `dev`, `gate`, `asan-ubsan`, `asan-ubsan-o0`, `tsan`. Only `gate` sets `CMAKE_COMPILE_WARNING_AS_ERROR`.
- **`strict-ast.query`** + **`cpp_ast.py`**: 9 verified 0-FP `clang-query` rules (`const` smart pointer ref, `throw e;` slicing, `cv.wait` without predicate, `extern "C"` without `noexcept`, `smart_ptr(x.get())`, swallowing `catch (...)`, container `push_back` slicing, `map::operator[]` read, `vector::erase(begin)` in a loop).
- **`example.clang-format`**: sample style for new projects and doc examples.
- **`check_suppressions.sh`**: enforces suppression rules 1 to 4 (§4); wired into `resolve_gate.sh` and hooks.

Never put `-Werror` in shipped files or `CMakeLists.txt` (use the `gate` preset). Never set `CMAKE_CXX_CLANG_TIDY`.

## When project rules override these standards

Project rules win with one boundary: author discipline always applies; tool configuration and language choices belong to the project.

| Always applies to code the agent writes or changes | Project may override |
| --- | --- |
| Suppression rules 1 to 5 | The gate commands and runner |
| The `// INVARIANT:` comment on casts, `memcpy` and placement `new` | The `.clang-tidy` and `.clang-format` files |
| The eight ownership and lifetime traps | The declared standard |
| No swallowed `catch (...)` | The exception policy |
| Never edit a project's config to make the gate pass | Naming and layout, through a named style guide |
| Report the configuration that governed the run | Whether a sanitizer tier exists |

**Existing violations:** report an existing bare `NOLINT` or `-Wno-` once as a note and leave it alone; never copy it into new code (`check_suppressions.sh --changed-since <rev>` checks added lines only). For allowed unsafe project choices (such as `using namespace std` in headers), follow the project, stay safe locally, and note the difference once.

**Tidy configuration:** files under a project `.clang-tidy` run without `--config-file` and without forced `-warnings-as-errors`, letting the project's `WarningsAsErrors` decide exit code. Files with no config use `strict-tidy.yaml`. `config:` lists all tidy files used; `note: weak-gate:` flags missing `WarningsAsErrors`, empty checks, disabled core groups (`bugprone-*`, `clang-analyzer-*`, `cert-*`, `cppcoreguidelines-*`), or presets setting `-w`/`-Wno-`.

**Standard and exceptions:** `-std=` comes from `compile_commands.json` (`std=mixed` if files disagree, `std=unset` with no database). The C++20 floor applies to new projects only; a declared lower standard wins (`../cpp-versions.md`). At C++23 return `std::expected`; below it use the project result type, `std::error_code`, or optional + error enum. Throw bans come from `-fno-exceptions` (`exceptions=forbidden`), `[[overrides]]`, or a style guide; when `unknown`, ask before throwing.

**Presets, CI and reporting:** preset projects use `[gate]` (`configure_preset`, `build_preset`, `test_preset`) or all-`gate` presets, else emit `candidate:`/`ask:` and no commands. CI files are `candidate:` lines only. Final reports repeat `config:`, every `note:`, and applied overrides.

**Overrides and shipped copies:** `[[overrides]]` entries require `key`, `scope`, `reason` (plus `value` if needed); allowed keys are `exceptions`, `std`, `style_guide`, `tidy_config`, `format_config`, `sanitizer_tier`. The owner writes this table; the agent never writes it. Never copy shipped files into a project unasked; a byte-identical copy is reported as `shipped`.

## Judgment rules not caught by tools

The deterministic gate enforces manual `mutex::lock`/`unlock`, `thread::detach`, `std::exit`, empty/swallowing `catch (...)`, `const smart_ptr&`, `smart_ptr(x.get())`, `throw e;` slicing, `cv.wait` without predicate, `extern "C"` without `noexcept`, container `push_back` slicing, `map::operator[]` reads, and `vector::erase(begin)` in loops. Review by hand for what remains judgment-only:

1. `shared_ptr` where a single owner (`unique_ptr`) suffices, and `shared_ptr` reference cycles.
2. A `string_view` or `span` stored as a class member past its owner's lifetime.
3. `auto x = v.front(); x.mutate();` meant to edit in place, or a by-value sink chosen over `const T&`.
4. Reference or iterator invalidation by `push_back`, `erase` or `insert`.
5. A `[this]` or `[&]` lambda outliving its owner across callbacks or threads.
6. Signed overflow, unsigned wrap on `size_t` subtraction, and float `==` where `-Wfloat-equal` is off.
7. `static_cast` narrowing (silent by design; prove range first or use a checked conversion).
8. Error returns without `[[nodiscard]]` on custom enum types (`bugprone-unused-return-value` covers `std::error_code` and `std::expected`, not custom enums).
9. `*e` on an empty `std::expected` (UB; check `has_value()` first).
10. An `assert` guarding external input (stripped under `NDEBUG`).
11. A quadratic scan where a lookup structure belongs, or unbounded growth (`std::string +=` in a loop without `reserve`).

For worked examples and `NOLINTBEGIN` syntax, see `../cpp-antipatterns.md`.
