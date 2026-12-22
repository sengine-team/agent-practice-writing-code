# C++ testing: frameworks, ctest, sanitizers, hardening and fuzzing

A green test run in C++ can mean nothing ran. The research measured two false greens on 2026-10-19. Plain `ctest` prints `No tests were found!!!` and exits 0 (cmake 4.4.3). A UBSan build that hits signed overflow prints `runtime error: signed integer overflow: 2147483647 + 1 cannot be represented in type 'int'` and also exits 0 (clang++ 22.1.8). This document says how to register tests, which flags make a failure exit non-zero, what each sanitizer tier costs and misses, and what a model gets wrong when it writes tests.

## Two false greens

Zero tests is a pass unless you ask for an error. The research measured these exit codes with cmake 4.4.3 on a project where nothing registered a test, and on a project with 7 tests:

| Command | Output | Exit |
| --- | --- | --- |
| `ctest` | `No tests were found!!!` | 0 |
| `ctest --no-tests=error` | `No tests were found!!!` and `Errors while running CTest` | 8 |
| `ctest --no-tests=ignore` | nothing | 0 |
| `ctest -R nomatch` (7 tests exist) | `No tests were found!!!` | 0 |
| `ctest -R nomatch --no-tests=error` | `Errors while running CTest` | 8 |

Always pass `--no-tests=error`, or set `"noTestsAction": "error"` in a test preset, as the shipped `strict-presets.json` does. Also read the count: `ctest -N | tail -1` must say `Total Tests: N` with N above zero. The same flag catches a typo in `-R` and a stale scope filter. The build document, [cpp-build.md](cpp-build.md), has the run order and the other measured exit codes.

A UBSan build must be non-recoverable. Build with `-fno-sanitize-recover=undefined` and the first report exits 1. The research found `UBSAN_OPTIONS=halt_on_error=1` was not enough on its own, because the build-time flag is what changed the exit code. The shipped `asan-ubsan` preset sets both. Section "Sanitizer tiers" has the rest.

## Which framework

Match the framework the repository already uses. Only when the repository has none, use GoogleTest. The versions below are from the GitHub API on 2026-10-19.

| Framework | Latest | Date | Use when |
| --- | --- | --- | --- |
| GoogleTest with GoogleMock | v1.18.0 | 2026-08-10 | The default. Needs C++17 at minimum. Release notes say new features go to `main`, not `v1.18.x` |
| Catch2 | v3.16.1 | 2026-10-08 | The repository already uses it, or you want `SECTION` and `GENERATE` to share setup. v3 is compiled, not header-only |
| doctest | v2.5.3 | 2026-07-06 | You want the fastest compile and tests next to the code. Single header. The research did not build it: UNVERIFIED |
| Boost.Test | Boost 1.92.0 | 2026-08-12 | The repository already depends on Boost. UNVERIFIED beyond the release tag |
| boost-ext/ut | v2.3.1 | 2025-04-02 | A C++20-only codebase that already uses it. Do not introduce it fresh. Not compiled: UNVERIFIED |

The research chose GoogleTest as the default for four reasons. The agent has seen the most of it. `gtest_discover_tests` registers every case in ctest. The split between `EXPECT_*` and `ASSERT_*` is explicit. Matchers, death tests and `TEST_P` tables exist. Catch2 has one cost: it registers one ctest entry per `TEST_CASE`, so a `GENERATE(table<...>)` case ran as the single test `sum of known cases`.

Property tests, snapshot tests and benchmarks were not built in the research, so everything about them is UNVERIFIED. rapidcheck has no releases or tags, so pin a commit SHA. ApprovalTests.cpp compares output with a committed `*.approved.txt`, and a reviewer must read the diff and never auto-approve it. Benchmarks (Google Benchmark v1.10.0, nanobench v4.6.0) belong in a Release build and never under a sanitizer. A benchmark number without a baseline is noise.

## CMake integration

The research built and ran 7 tests from GoogleTest v1.18.0 and Catch2 v3.16.1 with this file (clang++ 22.1.8, `-std=c++20`, cmake 4.4.3, Ninja). Configure took 1.7 s and the first build, frameworks included, took 5.5 s wall on 28 cores.

```cmake
include(CTest)                 # defines BUILD_TESTING and calls enable_testing()
if(BUILD_TESTING)
  include(FetchContent)
  FetchContent_Declare(googletest
    URL https://github.com/google/googletest/archive/refs/tags/v1.18.0.tar.gz
    DOWNLOAD_EXTRACT_TIMESTAMP TRUE)
  set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
  FetchContent_Declare(Catch2
    GIT_REPOSITORY https://github.com/catchorg/Catch2.git
    GIT_TAG v3.16.1 GIT_SHALLOW TRUE)
  FetchContent_MakeAvailable(googletest Catch2)

  include(GoogleTest)
  add_executable(acc_gtest tests/gtest_acc.cpp)
  target_link_libraries(acc_gtest PRIVATE acc GTest::gtest_main GTest::gmock)
  gtest_discover_tests(acc_gtest PROPERTIES LABELS unit)

  include(Catch)
  add_executable(acc_catch tests/catch_acc.cpp)
  target_link_libraries(acc_catch PRIVATE acc Catch2::Catch2WithMain)
  catch_discover_tests(acc_catch PROPERTIES LABELS unit)
endif()
```

Pin FetchContent by tag or SHA, because a floating branch makes the gate non-reproducible. `find_package(GTest REQUIRED)` also worked with the system GoogleTest 1.18.0. The "system if present, else fetch" form, `FetchContent_Declare(... FIND_PACKAGE_ARGS)`, was not run: UNVERIFIED.

A test executable that never calls `gtest_discover_tests` builds and registers nothing. The research built `forgot.cpp` that way: `ctest -N | grep -c Forgot` printed `0`, and running `./forgot` by hand printed `[  FAILED  ] Forgot.AlwaysFails`. Call `gtest_discover_tests` or `catch_discover_tests` for every test executable. To detect a missed one, compare the names in `ctest -N` with the binary's `--gtest_list_tests`.

These `ctest` forms all ran in the research:

```bash
ctest --test-dir build --output-on-failure --schedule-random -j8
ctest --test-dir build -L unit -N          # list tests with label "unit" (7 listed)
ctest --test-dir build -R 'Sum\.Empty' -N  # name regex (1 matched)
ctest --test-dir build --stop-on-failure
ctest --test-dir build --repeat until-fail:2 -R Float   # flake hunting
ctest --test-dir build --rerun-failed --output-on-failure
ctest --test-dir build --no-tests=error
```

A header-only library needs an `INTERFACE` target and a test executable that links it. A one-translation-unit-per-header check catches a header that is not self-contained. That CMake block, and `CMAKE_VERIFY_INTERFACE_HEADER_SETS` (CMake 3.24 and later) for the same job, were not compiled in the research: UNVERIFIED.

## Layout and naming

- `tests/` mirrors `src/`: `tests/foo_test.cpp` for `src/foo.cpp`. Use one test executable per library or module, not per file, to keep link time down.
- Test through the public API. If private logic is hard to reach, the design is wrong. Do not write `#define private public` and do not `friend` the test.
- GoogleTest names are `TEST(Suite, Behavior)`: Suite is the type or function and Behavior is a sentence such as `EmptyIsZero`. Catch2 names are `TEST_CASE("sum of empty is zero", "[sum]")`.
- Use `TEST_F` only when several tests share setup. Otherwise write plain `TEST` with a small helper. A fixture is constructed fresh for each test, so its state does not leak.
- Use `TEST_P` with `INSTANTIATE_TEST_SUITE_P` in GoogleTest and `GENERATE` in Catch2 for tables. Discovery named these cases like `Cases/SumParam.Matches/({ 1, 2, 3 }, 6)`.
- Use GoogleMock only at real seams: network, clock, filesystem. Prefer a hand-written fake for anything with more than a couple of methods.

The block below is a minimal GoogleTest file. The research compiled and ran it against GoogleTest v1.18.0. Here it is `illustrative` because the doc harness does not link GoogleTest. The harness only parses it, and skips the block when the GoogleTest headers are not installed.

```cpp
// illustrative slug=gtest_basics
#include <gtest/gtest.h>

#include <cstdint>
#include <numeric>
#include <vector>

namespace {

auto sum(const std::vector<std::int32_t>& values) -> std::int64_t {
    return std::accumulate(values.begin(), values.end(), std::int64_t{0});
}

} // namespace

TEST(Sum, EmptyIsZero) { EXPECT_EQ(sum({}), 0); }

TEST(Sum, DoesNotOverflowInt32) {
    const std::vector<std::int32_t> values{INT32_MAX, INT32_MAX};
    EXPECT_EQ(sum(values), 4294967294LL);
}

TEST(Float, SumIsNearNotEqual) { EXPECT_NEAR(0.1 + 0.2, 0.3, 1e-12); }
```

## What a model gets wrong by default in tests

The research listed these. Check each one in tests you write or review.

1. **A test that asserts nothing, or asserts a tautology.** `EXPECT_EQ(f(x), f(x))`, or an expected value recomputed with the same formula as the code, passes forever. Neither the compiler nor ctest flags a test with zero assertions, and `(void)x` silences the unused warning. Mutation testing (mull 0.34.2) is the tool that would find it, but it was not installed: UNVERIFIED. Otherwise it is review.
2. **`ASSERT_` and `EXPECT_` mixed up.** `ASSERT_*` aborts the test, so use it for a precondition such as `ASSERT_NE(p, nullptr)` before `*p`. `EXPECT_*` continues and reports every failure, so it is the default. Neither throws, so neither stops an exception escaping from a worker thread. `ASSERT_TRUE` in a helper that returns non-void is a compile error under gcc (`void value not ignored as it ought to be`), because the macro does `return;`. To fix it, make the helper `void`, use `EXPECT_*`, or wrap the call in `ASSERT_NO_FATAL_FAILURE(helper())`.
3. **Order dependence and static state.** The research wrote a test that passed only if an earlier test had set a `static int`. Run directly with `--gtest_shuffle --gtest_random_seed=1` it failed, and seeds 2 and 3 passed, so one seed is not enough. Under `ctest` with `gtest_discover_tests` it failed every time, because discovery runs each test in its own process and the earlier test never ran. That isolation is useful. It exposes in-process order dependence that running the binary in declaration order hides. Reset state in the fixture's constructor or `SetUp`, not once.
4. **Sleeps as synchronization.** `std::this_thread::sleep_for(100ms)` then an assert is flaky under load and slower under TSan. Use a condition variable, a latch, a future or an injected clock, and test the seam.
5. **Tests that reach into private state** with `#define private public` or `friend class`.
6. **Floating-point compare with `==`.** Use `EXPECT_NEAR(a, b, tol)`, `EXPECT_DOUBLE_EQ` (4 ULP) or `EXPECT_THAT(x, DoubleNear(...))`. The research confirmed that `EXPECT_NEAR(0.1 + 0.2, 0.3, 1e-12)` passes while `0.1 + 0.2 == 0.3` is false. `-Wfloat-equal` finds the comparison in code, but it is not in `-Wall -Wextra -Wpedantic`.
7. **Mock overuse.** Mocking value types and pure functions makes the test restate the implementation. Mock I/O seams only, and use `NiceMock` or a fake so call order is not over-specified.
8. **A test target that is never registered**, and a run that ignores `No tests were found!!!`. See the two false greens above.
9. **Release-only test runs.** `assert()` is compiled out with `NDEBUG`, so asserts in the code under test never fire. Test builds should be Debug or at least not define `NDEBUG`.
10. **Treating a clean sanitizer run as proof.** Sanitizers see only executed paths, and only what the optimizer left.
11. **A recoverable UBSan build.** See the first section.
12. **Death tests with threads or sanitizers.** `GTEST_FLAG_SET(death_test_style, "threadsafe")` is the documented fix. Not run in the research: UNVERIFIED.
13. **Shared file paths.** Tests that write into the source tree or to a fixed `/tmp/x` collide under `ctest -j`. Use `testing::TempDir()` or a unique directory per test. A test that needs data files also needs `WORKING_DIRECTORY` on `gtest_discover_tests`; that one was not run: UNVERIFIED.

The two blocks below are real. The first compares floats with a named tolerance and passes the gate, and the harness runs it. The second is a test body that checks nothing and the whole gate accepts it; the harness compiles and tidies it and never runs it.

```cpp
// good slug=float_tolerance_good
#include <cmath>

namespace {

auto close_to(double actual, double expected, double tolerance) -> bool {
    return std::abs(actual - expected) <= tolerance;
}

} // namespace

auto main() -> int {
    return close_to(0.1 + 0.2, 0.3, 1e-12) ? 0 : 1;
}
```

```cpp
// bad-behavior slug=no_assert_bad
#include <numeric>
#include <vector>

namespace {

auto sum(const std::vector<int>& values) -> int {
    return std::accumulate(values.begin(), values.end(), 1);
}

void test_sum() {
    const int total = sum({1, 2, 3});
    static_cast<void>(total);
}

} // namespace

auto main() -> int {
    test_sum();
    return 0;
}
```

Here `sum` starts the accumulation at 1 and returns 7 for `{1, 2, 3}`. The test calls it and exits 0 without comparing anything.

This order-dependent GoogleTest pair is also from the research. `Second` passes only if `First` ran earlier in the same process.

```cpp
// illustrative slug=gtest_order_bad
#include <gtest/gtest.h>

static int g_count = 0;

TEST(Order, First) {
    g_count = 1;
    EXPECT_EQ(g_count, 1);
}

TEST(Order, Second) { EXPECT_EQ(g_count, 1); }
```

## Sanitizer tiers

The spec gives three tiers. The costs are from the toy project in the research: one library translation unit, two test translation units, and GoogleTest and Catch2 built from source, on 28 threads.

| Tier | When | Steps | Measured cost |
| --- | --- | --- | --- |
| 1 | Every edit | `clang-format --dry-run -Werror` on touched files, incremental strict build, `clang-tidy` on touched files, scoped `ctest -R <scope> --no-tests=error` | About 0.5 s: format 0.03 s, build 0.34 s, tidy 0.14 s, scoped ctest 0.01 s |
| 2 | Before merge or hand-off | Full `gate` preset build, whole-project tidy, full `ctest` with output on failure, random order and `noTestsAction: error`, then the `asan-ubsan` preset build and run. For a changed parser, also a 5 to 30 s fuzz smoke run | Only the sanitizer step was measured: cold ASan and UBSan configure, build and ctest took 20.0 s, and the warm ctest run took 0.025 s. The gate build and whole-project tidy were not measured |
| 3 | Periodic or CI | TSan for any code with threads, longer fuzzing, MSan if an instrumented libc++ exists, coverage, mutation testing, a `-D_GLIBCXX_DEBUG` build, an `-O0` sanitizer rebuild when a bug is suspected | Cold TSan configure, build and ctest took 19.1 s. The rest was not measured |

The cold numbers are dominated by building the two test frameworks inside each preset's own build directory, and they scale with project size, not with the toy. Cache the preset build directories between runs.

Run tier 2 with the shipped presets:

```bash
cmake --preset asan-ubsan && cmake --build --preset asan-ubsan && ctest --preset asan-ubsan
cmake --preset tsan       && cmake --build --preset tsan       && ctest --preset tsan
```

The shipped `strict-presets.json` has five presets: `dev`, `gate`, `asan-ubsan`, `asan-ubsan-o0` and `tsan`. All three sanitizer presets use `clang++`. `asan-ubsan` builds at `-O1` with `-fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-omit-frame-pointer -g -D_GLIBCXX_ASSERTIONS`. `asan-ubsan-o0` is the same at `-O0`. `tsan` builds at `-O1` with `-fsanitize=thread`. Their test presets inherit `dev`, so they get `noTestsAction: error`, random order and `outputOnFailure`. The two ASan presets set `ASAN_OPTIONS` to `detect_leaks=1:strict_string_checks=1:detect_stack_use_after_return=1` and `UBSAN_OPTIONS` to `print_stacktrace=1:halt_on_error=1`. The TSan preset sets `TSAN_OPTIONS` to `halt_on_error=1:second_deadlock_stack=1`.

The global `CMAKE_CXX_FLAGS` in these presets also reaches FetchContent dependencies, so GoogleTest and Catch2 were built sanitized, which is correct and needed. Every target that links a sanitized library needs the same `-fsanitize` flags. Putting `add_compile_options` in a `CMakeLists.txt` is the other option, but then a preset can no longer toggle it without editing the project.

### Flags and exit codes

| Sanitizer | Flag | Catches | Compilers |
| --- | --- | --- | --- |
| ASan | `-fsanitize=address` | heap, stack and global overflow, use after free, double free, stack use after return, leaks (LeakSanitizer is bundled on Linux) | clang, gcc |
| UBSan | `-fsanitize=undefined` | the sub-checks below | clang, gcc |
| TSan | `-fsanitize=thread` | data races, lock-order inversion | clang, gcc |
| MSan | `-fsanitize=memory -fsanitize-memory-track-origins` | reads of uninitialized memory | clang only; gcc says `unrecognized argument to -fsanitize=: memory` |
| LSan alone | `-fsanitize=leak` | leaks only, lowest overhead | clang, gcc |
| CFI | `-flto -fvisibility=hidden -fsanitize=cfi-vcall` | bad virtual call, bad cast | clang only, needs LTO |
| libFuzzer | `-fsanitize=fuzzer` | the fuzzing driver | clang only; gcc says unrecognized |

Always add `-g -fno-omit-frame-pointer`. The research measured these exit codes: ASan 1, UBSan with no-recover 1, TSan 66, LSan 23, MSan 1. `MSAN_OPTIONS=exitcode=77` changed the MSan code to 77.

Three combinations fail. ASan and TSan cannot be combined: clang says `invalid argument '-fsanitize=address' not allowed with '-fsanitize=thread'`, and gcc says `'-fsanitize=thread' is incompatible with '-fsanitize=address'`. Use separate builds. TSan and MSan also cannot combine with ASan. ASan and UBSan combine fine. MSan needs the whole program, including the C++ standard library, to be instrumented. The supported route is an MSan-built libc++, which was not installed on this machine, so MSan with iostream or containers is UNVERIFIED and a CI-only tier.

`-fsanitize=undefined` on clang turns on: `alignment, bool, builtin, bounds, enum, function, integer-divide-by-zero, nonnull-attribute, null, object-size, pointer-overflow, return, returns-nonnull-attribute, shift, signed-integer-overflow, unreachable, vla-bound, vptr`. These are opt-in and not in that set:

| Flag | What it finds |
| --- | --- |
| `-fsanitize=float-divide-by-zero` | `1.0/0`, which IEEE defines but is usually a bug |
| `-fsanitize=implicit-conversion` | silent narrowing or sign change. It does not check explicit casts such as `static_cast<int>(long)` |
| `-fsanitize=unsigned-integer-overflow` | unsigned wraparound, which is defined but often a bug. Clang only |
| `-fsanitize=integer` | a group that includes the implicit-conversion and unsigned-overflow checks |
| `-fsanitize=nullability` | null passed to `_Nonnull`. Not run: UNVERIFIED |

### Other ways to make UBSan stop

All were verified on the signed overflow program. `-fsanitize-trap=undefined` links no runtime library and the program traps with SIGILL, exit 132, and no message. That suits production hardening and is a poor fit for diagnosis. `-fsanitize-minimal-runtime` prints a terse `ubsan: add-overflow by 0x...` and continues, so it is for production only. `UBSAN_OPTIONS=print_stacktrace=1` adds a stack trace.

### The harness runs real sanitizer failures

This block signs an overflow the optimizer cannot fold, because `argc` is only known at run time. Built with `-fsanitize=undefined -fno-sanitize-recover=undefined`, the harness requires a positive exit code.

```cpp
// bad-behavior sanitizer=ubsan slug=ubsan_overflow_bad
#include <limits>

auto main(int argc, char** /*argv*/) -> int {
    const int largest = std::numeric_limits<int>::max();
    const int next = largest + argc;
    return next > 0 ? 0 : 1;
}
```

This block reads one element past the end of a heap vector. Built with `-fsanitize=address` the harness requires a positive exit code. A plain build of the same shape printed garbage and exited 0 in the research (`135121`, gcc 16.2.1, `-O2`).

```cpp
// bad-behavior sanitizer=asan slug=asan_vector_bad
#include <cstddef>
#include <vector>

auto main(int argc, char** /*argv*/) -> int {
    const std::vector<int> values(4, 1);
    return values[static_cast<std::size_t>(argc) + 3];
}
```

## What sanitizers miss

The research ran a set of defect programs with `clang++ 22.1.8 -std=c++20 -g -O1 -fno-omit-frame-pointer -fsanitize=address,undefined`. Most were caught: heap overflow, use after free, signed overflow, null member access, a dangling `string_view`, an out-of-range `vector::operator[]`, a leak, a stack overflow through `strcpy`, a shift that was too large, and a data race under TSan. Three were missed at `-O1` and caught at `-O0`:

| Defect | At `-O1` | At `-O0` |
| --- | --- | --- |
| Double free | missed: the compiler removed the free pair | `ERROR: AddressSanitizer: attempting double-free` |
| Returning a pointer to a local | missed: inlined, it printed 7. clang also warns `-Wreturn-stack-address` at compile time | `ERROR: AddressSanitizer: stack-use-after-return` |
| Branch on an uninitialized value (MSan) | missed: the branch was folded away. A `malloc` plus read variant was caught at `-O1` | `WARNING: MemorySanitizer: use-of-uninitialized-value` |

A sanitizer sees only what the optimizer left behind. Undefined behavior the compiler can see is treated as unreachable and removed. Keep `-O1` as the default for speed and use the `asan-ubsan-o0` preset when a bug is suspected and the `-O1` run is clean.

C++ has no single tool like Rust's MIRI. A clean ASan and UBSan run is necessary and not sufficient. ASan and LSan cover memory errors on executed paths at about 2x slowdown. UBSan covers its listed checks and not strict-aliasing violations, most data-race undefined behavior, lifetime or provenance violations beyond what ASan sees, ODR violations, uninitialized reads, or use of a moved-from object. TSan needs a run that actually exercises the race.

None of them proves anything about code on the far side of a foreign function boundary unless that code is built with the sanitizer too.

`constexpr` evaluation rejects undefined behavior in a constant expression, so a `static_assert` over a logic function is a free check for the cases it reaches. That follows from the standard and the research did not run it as an experiment: UNVERIFIED.

## Hardening flags

These changed what a bad program does. They are not substitutes for the sanitizers. The measurements are gcc 16.2.1 with libstdc++ at `-O2`.

For `std::vector<int> v{1, 2, 3}` read at `v[argc + 5]`:

- A plain build printed garbage (`135121`) and exited 0.
- `-D_GLIBCXX_ASSERTIONS` aborted with exit 134 and `Assertion '__n < this->size()' failed.` Clang with libstdc++ and the same flag aborts with the same message.
- `-D_GLIBCXX_DEBUG` aborted with a longer message. It changes the ABI of standard containers: every translation unit and every linked library must use it. Use it in a dedicated debug build and never in a build that links prebuilt libraries.
- `-fhardened -O2` (gcc) aborted with the assertion message, exit 134.

The shipped `asan-ubsan` presets already pass `-D_GLIBCXX_ASSERTIONS`. The block below is a program that stays inside a vector and is checked by the harness. The out-of-range form is the `asan_vector_bad` block above, and it is not run without a sanitizer.

```cpp
// good slug=bounds_checked_good
#include <vector>

auto main() -> int {
    const std::vector<int> values{1, 2, 3};
    return values.at(2) == 3 ? 0 : 1;
}
```

`-fhardened` is a GCC flag and clang has no equivalent. The research confirmed through predefined macros that it turns on `_FORTIFY_SOURCE=3`, `_GLIBCXX_ASSERTIONS` and PIE (`__PIE__ 2`). The documentation says it also adds a stack protector, stack-clash protection, `-fcf-protection=full`, trivial automatic-variable initialization, and the linker flags `relro,now`, but only the first three were confirmed. At `-O0` gcc warns `'_FORTIFY_SOURCE' is not enabled by '-fhardened' because optimizations are turned off [-Whardened]`.

`-D_FORTIFY_SOURCE=3` needs `-O1` or higher. A `memcpy` of 12 bytes into a `char[8]` gave `*** buffer overflow detected ***: terminated` and exit 134.

The clang set that compiled was `-O2 -fstack-protector-strong -fstack-clash-protection -fcf-protection=full -D_FORTIFY_SOURCE=3 -ftrivial-auto-var-init=zero -fPIE`, linked with `-pie -Wl,-z,relro,-z,now`. `-ftrivial-auto-var-init=zero` printed `0` for an uninitialized stack array where plain g++ printed `28743`. It hides the bug, so use it as a production layer and not instead of MSan or warnings in test builds.

libc++ hardening modes (`_LIBCPP_HARDENING_MODE_FAST`, `EXTENSIVE`, `DEBUG`) were not testable because libc++ was not installed: UNVERIFIED. Read the libc++ Hardening page and check the macro names against the installed version before use.

## Fuzzing

Write a fuzz target when you write or change code that parses untrusted bytes or text: file formats, network protocols, deserializers, config parsers, decompressors, regex-like engines. The target is about 10 lines. The research planted a missing bounds check in a length-prefixed parser, and libFuzzer (clang++ 22.1.8) found it in under 1 s of wall time as `ERROR: AddressSanitizer: heap-buffer-overflow` and wrote a `crash-<hash>` file. With the fix, the same fuzzer ran 5 s, did 1426685 runs in 6 s, and exited 0.

The bad parser below reads `len` bytes after the length byte with no check that they exist. Its `main` replays a three-byte input that claims five bytes, and the harness builds it with ASan and requires a positive exit code.

```cpp
// bad-behavior sanitizer=asan slug=parser_overread_bad
#include <cstddef>
#include <cstdint>
#include <numeric>
#include <vector>

namespace {

auto parse_first(const std::uint8_t* data, std::size_t size) -> std::vector<std::uint8_t> {
    if (size == 0) {
        return {};
    }
    const std::size_t length = data[0];
    return {data + 1, data + 1 + length};
}

} // namespace

auto main() -> int {
    const std::vector<std::uint8_t> input{5, 1, 2};
    const auto record = parse_first(input.data(), input.size());
    return std::accumulate(record.begin(), record.end(), 0) > 0 ? 0 : 1;
}
```

The fixed parser checks the length against the bytes left, and the fuzz target feeds it arbitrary input. The harness compiles this block, runs tidy on it and does not link it, because libFuzzer supplies `main`.

```cpp
// good slug=fuzz_target_good
#include <cstddef>
#include <cstdint>
#include <vector>

namespace {

auto parse_first(const std::uint8_t* data, std::size_t size) -> std::vector<std::uint8_t> {
    if (size == 0) {
        return {};
    }
    const std::size_t length = data[0];
    if (length > size - 1) {
        return {};
    }
    return {data + 1, data + 1 + length};
}

} // namespace

extern "C" auto LLVMFuzzerTestOneInput(const std::uint8_t* data, std::size_t size) -> int {
    static_cast<void>(parse_first(data, size));
    return 0;
}
```

Build the target with `-fsanitize=fuzzer` only on the fuzz executable. The library under test gets the same sanitizer flags from the shared preset, or `-fsanitize=fuzzer-no-link` for coverage instrumentation only.

```bash
clang++ -std=c++20 -g -O1 -fsanitize=fuzzer,address,undefined parse.cpp fuzz_parse.cpp -o fuzz_parse
mkdir -p corpus
( ulimit -c 0; ./fuzz_parse corpus -max_total_time=5 )
```

gcc has no `-fsanitize=fuzzer`, so fuzzing needs clang or AFL++. Run `./fuzz_parse crash-<hash>` to reproduce a crash. Commit the crashing input into a `tests/regression/` corpus and replay it in the normal test build as a plain test, so the fuzzer is not needed to prevent a regression. `./fuzz_parse corpus -runs=0` should replay a directory; it was not run: UNVERIFIED.

`FuzzedDataProvider` (`<fuzzer/FuzzedDataProvider.h>`), AFL++ v5.03c, Google FuzzTest (date tag 2026-06-29) and OSS-Fuzz were not built or used: UNVERIFIED. OSS-Fuzz is for open-source projects Google accepts and does not apply to private repositories.

Do not require a long run. Use a 5 to 30 s smoke run in tier 2 for a changed parser, and long runs in tier 3.

## Coverage, Valgrind and mutation testing

Coverage is a floor and never a goal. Do not make "reach X%" the done condition for an agent, because it invites tests that execute code without asserting anything. Clang source-based coverage worked: compile with `-fprofile-instr-generate -fcoverage-mapping`, run with `LLVM_PROFILE_FILE=c.profraw ./cov`, then `llvm-profdata merge -o c.profdata c.profraw` and `llvm-cov report ./cov -instr-profile=c.profdata`. The report showed `proj/src/acc.cpp ... 100.00%`. `llvm-cov show` gives a per-line view and `llvm-cov export` writes lcov or JSON.

GCC `--coverage` with gcov failed in the research's one attempt (`acc.gcno: cannot open notes file`) because of how the command was run, so GCC coverage inside CMake and `gcovr` are UNVERIFIED.

Valgrind, Helgrind and heaptrack were not installed, so everything here is UNVERIFIED. They are slower alternatives (10 to 50 times) that need no recompile, and they conflict with ASan, so do not run both at once. The command forms are `valgrind --error-exitcode=1 --leak-check=full ./test`, `valgrind --tool=helgrind ./test` and `heaptrack ./prog`. Mutation testing with mull or dextool is advisory tier 3 and was not installed: UNVERIFIED.

## When the project's rules differ

A project's own test framework, test layout, CMake test registration, sanitizer setup, CI and declared standard win over everything above. If the project uses Catch2, doctest or Boost.Test, write tests in that framework and never add GoogleTest beside it. If it has its own sanitizer presets or no sanitizer tier at all, use its presets by name, read from its files, and say in the report whether a sanitizer tier ran. Never edit a project's configuration to make a test or a sanitizer pass. Existing tests that assert nothing, sleep, or share static state are reported and left alone unless the task is to fix them.

What stays fixed for code you write or change: pass `--no-tests=error` to every `ctest` run, register every test executable, build the sanitizer tier non-recoverable, and keep the suppression rules in [cpp-antipatterns.md](cpp-antipatterns.md).
