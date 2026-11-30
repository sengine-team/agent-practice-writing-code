# C++ command-line programs: parsing, exit codes, streams and signals

Do not assume a C++ argument parser exits with status 2 on bad usage. The research built CLI11 2.7.2 with g++ 16.2.1 on 2026-10-19: `./demo -n 0` printed `--count: Value 0 not in range [4.94066e-324 - 1.79769e+308]` and `Run with --help for more information.`, and **exited with code 105**. CLI11 has its own `ExitCodes` enum, and a validation error is 105. A script that checks for 2 will never see it. This document sets the exit-code contract first, then the parser choice, the stdout and stderr split, how `main` ends, and signals.

## Decide the exit-code contract before choosing a parser

Write the contract down before the first flag: which code means success, which means a usage error, which means a runtime failure. Then make the parser's own codes match it. The research measured the CLI11 code (105 for a validation error), and it did not measure CLI11's other codes. Read the enum in the pinned version's header instead of guessing.

With CLI11 there are two ways to keep the contract. Catch `CLI::ParseError` and map `e.get_exit_code()` yourself, or document CLI11's codes as the contract. The first is better when scripts depend on the program. The sketch below is the library's documented API and is unverified here, because CLI11 is not installed. The 105 above is the research's measured result from a real build.

```cpp
// illustrative slug=cli11_contract_sketch
#include <CLI/CLI.hpp>
#include <cstdlib>

namespace {

constexpr int kUsageError = 2;

} // namespace

auto main(int argc, char** argv) -> int {
    CLI::App app{"demo"};
    int count = 1;
    app.add_option("-n,--count", count, "count")->check(CLI::Range(1, 1000));
    try {
        app.parse(argc, argv);
    } catch (const CLI::ParseError& error) {
        // app.exit prints help or the message; the return value is CLI11's own code.
        const int code = app.exit(error);
        return code == 0 ? EXIT_SUCCESS : kUsageError;
    }
    return EXIT_SUCCESS;
}
```

The research also noted that `CLI::PositiveNumber` on an `int` prints the range of a `double`, which is confusing. Use `CLI::Range(1, INT_MAX)` or a range that fits the type. `CLI11_PARSE(app, argc, argv)` is the short form: it prints the message and returns the library's code from `main`. That keeps CLI11's code, so it does not fit a contract that says 2.

The same function in plain C++ shows the shape of an exit-code map that does not depend on any library. The harness runs this block.

```cpp
// good slug=exit_code_map_good
#include <cstdlib>
#include <string_view>

namespace {

enum class Outcome { ok, usage, failure };

constexpr auto exit_code(Outcome outcome) -> int {
    switch (outcome) {
    case Outcome::ok:
        return EXIT_SUCCESS;
    case Outcome::usage:
        return 2;
    case Outcome::failure:
        return EXIT_FAILURE;
    }
    return EXIT_FAILURE;
}

constexpr auto classify(std::string_view flag) -> Outcome {
    if (flag == "--run") {
        return Outcome::ok;
    }
    if (flag.starts_with("--")) {
        return Outcome::usage;
    }
    return Outcome::failure;
}

} // namespace

auto main() -> int {
    static_assert(exit_code(classify("--run")) == 0);
    static_assert(exit_code(classify("--bogus")) == 2);
    static_assert(exit_code(classify("bogus")) == 1);
    return EXIT_SUCCESS;
}
```

One exit status is a single byte on Linux. Do not return a negative number or one above 255 and expect it to survive. This follows from how the operating system reports status. The research did not measure it, so it is an unverified rule here.

## Which parser

CLI11 2.7.2 is the default. It is header-only by default, BSD-3-Clause, needs C++11, and gives the target `CLI11::CLI11`. The versions below are from the research on 2026-10-19.

| Library | Version | Pick when |
| --- | --- | --- |
| CLI11 | 2.7.2 | The default. Subcommands, validators, a config file option, generated help. |
| cxxopts | 3.3.1 | A tiny tool with few flags. The target is `cxxopts::cxxopts`. Its README notes that it requires `<regex>`, and [cpp-services.md](cpp-services.md) says what that engine costs. |
| Boost.Program_options | Boost 1.92.0 | Boost is already a dependency. Otherwise avoid it. |
| argparse (p-ranav) | 3.2 | A single header with a Python-style interface. Reasonable. |
| Lyra | 1.8.0 | Exists and is maintained. |
| abseil flags | abseil 20260817.0 | Only inside a Google-stack code base. It is a global flag registry. |

Do not use a global flag registry (abseil flags, gflags) in a library. Any code that links the library then shares its flags.

Pin CLI11 with FetchContent. The research built this exact form with g++ 16.2.1, `-std=c++23` and `-Wall -Wextra -Wpedantic -Werror`. `SYSTEM` keeps the third-party headers from tripping `-Werror`.

```cmake
include(FetchContent)
FetchContent_Declare(CLI11
  GIT_REPOSITORY https://github.com/CLIUtils/CLI11.git
  GIT_TAG v2.7.2
  GIT_SHALLOW TRUE
  SYSTEM)
FetchContent_MakeAvailable(CLI11)
target_link_libraries(app PRIVATE CLI11::CLI11)
# or: find_package(CLI11 CONFIG REQUIRED)
```

## Results to stdout, diagnostics to stderr

Write what the program produces to stdout and everything about its own health to stderr. A pipeline reads stdout, so an error message on it corrupts the data. Use `std::println` for stdout and `std::println(stderr, ...)` for stderr. The research compiled `std::println(stderr, ...)` with g++ 16.2.1 and measured that both streams share the C stdio buffers. With stdout piped, stderr text appears first, because stdout is fully buffered. Do not rely on the order of the two streams when both go to one pipe.

`std::print` needs C++23 and libstdc++ 14, libc++ 18 or MSVC 19.37 (cppreference, fetched 2026-10-19). Under an older standard use `fmt::print` from {fmt}, or `std::format` (C++20) with a stream. The research did not find a CLI11 help-stream measurement, so which stream `--help` uses is UNVERIFIED here.

The block writes one result and one diagnostic. The harness runs it and it exits 0.

```cpp
// good slug=streams_good std=23
#include <cstdlib>
#include <exception>
#include <print>

auto main() -> int {
    try {
        std::println("result: {}", 42);
        std::println(stderr, "warning: using the default of {}", 42);
    } catch (const std::exception&) {
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
```

The mistakes are `std::cout` for diagnostics, `std::cerr` for normal output, and mixing iostream with stdio without `sync_with_stdio`. `printf` and `std::cout <<` are worse than `std::println` because they are not checked at compile time. [cpp-services.md](cpp-services.md) covers format strings in more detail.

## Let `main` return

`std::exit` ends the process without running the destructors of automatic objects. The research measured it with g++ 16.2.1 `-std=c++23`: a program with a local guard whose destructor prints `dtor` printed it on a normal run, and printed nothing and exited 1 when it called `std::exit(1)` on the same path. Buffers owned by those objects are not flushed, and locks and files are not released the way the code expects. `std::quick_exit` and `_Exit` skip even more.

The block below compiles clean, and the harness never runs it, because `bad-behavior` without a sanitizer is checked only by format, compile and tidy. Its defect is the skipped destructor.

```cpp
// bad-behavior slug=exit_skips_destructors_bad
#include <cstdio>
#include <cstdlib>

namespace {

struct Guard {
    Guard() = default;
    Guard(const Guard&) = delete;
    auto operator=(const Guard&) -> Guard& = delete;
    ~Guard() { static_cast<void>(std::puts("dtor")); }
};

void fail_fast(int code) {
    std::exit(code);
}

} // namespace

auto main(int argc, char** /*argv*/) -> int {
    const Guard guard;
    if (argc > 1) {
        fail_fast(1);
    }
    return 0;
}
```

Return a code from `main` instead, so the guard runs. Pass the failure up as a value or an exception and convert it in one place. The block below does that. The harness runs it, and the destructor sets a flag that `main` reads after the guard's scope ends, to show the destructor ran.

```cpp
// good slug=main_returns_good
#include <cstdlib>
#include <exception>
#include <stdexcept>
#include <string>

namespace {

struct Flag {
    bool released = false;
};

class Guard {
public:
    explicit Guard(Flag& flag) : flag_(flag) {}
    Guard(const Guard&) = delete;
    auto operator=(const Guard&) -> Guard& = delete;
    ~Guard() { flag_.released = true; }

private:
    Flag& flag_;
};

auto run(Flag& flag, bool fail) -> int {
    const Guard guard{flag};
    if (fail) {
        throw std::runtime_error("bad input");
    }
    return EXIT_SUCCESS;
}

auto run_guarded(Flag& flag, bool fail) -> int {
    try {
        return run(flag, fail);
    } catch (const std::exception& error) {
        const std::string message = error.what();
        return message.empty() ? 3 : EXIT_FAILURE;
    }
}

} // namespace

auto main() -> int {
    Flag flag;
    const int code = run_guarded(flag, true);
    return code == EXIT_FAILURE && flag.released ? EXIT_SUCCESS : 1;
}
```

Do not call `std::exit`, `std::quick_exit` or `_Exit` from deep code. The one place that decides the exit code is `main`.

## Catch everything at the top of `main`

An exception that leaves `main` calls `std::terminate`. That is a language rule. The research ran it and then withdrew the run, so the runtime result, meaning the message and the exit status, is **UNVERIFIED** here. Only the compile-time side stands. In the research's test programs `bugprone-exception-escape` (clang-tidy 22.1.8) flagged `main`. The same check also flagged a `main` that only called `std::println`, because formatting can throw (observation on 2026-10-19, not a research measurement). That is why the `streams_good` block wraps its output in a `try`. Wrap `main` in a `try` block. This is the C++ counterpart of a `Result`-returning `main` in Rust.

The shape is a small `run` function that may throw and a `main` that turns every error into a message on stderr and a code. The block above, `main_returns_good`, shows the conversion. A catch-all that only translates the error at the top of the program is allowed by the suppression rules in [cpp-antipatterns.md](cpp-antipatterns.md). One that swallows the error is not. [cpp-errors.md](cpp-errors.md) covers how errors travel before they reach `main`.

## Signals: set a flag and return

A signal handler may run between any two instructions. It must be `extern "C"`-compatible, and it may only touch a lock-free `std::atomic` or a `volatile std::sig_atomic_t`. The main loop polls the flag and shuts down in order. The research compiled and ran this shape with g++ 16.2.1: a `std::atomic<bool>` with `static_assert(std::atomic<bool>::is_always_lock_free)`, a handler that stores `true`, and a loop on `!stop.load()`.

The block below raises `SIGINT` against itself with a handler installed, which ends the program normally, so the harness can run it. It uses `volatile std::sig_atomic_t` held in a function-local static, which keeps a non-const global out of the file and satisfies `cppcoreguidelines-avoid-non-const-global-variables`, a check the shipped baseline leaves on (observation, clang-tidy 22.1.8, 2026-10-19).

```cpp
// good slug=signal_flag_good
#include <csignal>
#include <cstdlib>

namespace {

auto stop_flag() -> volatile std::sig_atomic_t& {
    static volatile std::sig_atomic_t flag = 0;
    return flag;
}

void on_signal(int /*signal*/) {
    stop_flag() = 1;
}

} // namespace

auto main() -> int {
    if (std::signal(SIGINT, on_signal) == SIG_ERR) {
        return EXIT_FAILURE;
    }
    if (std::raise(SIGINT) != 0) {
        return EXIT_FAILURE;
    }
    return stop_flag() == 1 ? EXIT_SUCCESS : EXIT_FAILURE;
}
```

Never log, allocate, lock a mutex, throw or call `std::exit` inside a handler. None of those is async-signal-safe. The research's example of the mistake is a handler that calls `spdlog::info("bye")` and `std::exit(0)`. Here is the same mistake with `std::println`. On 2026-10-19 clang-tidy 22.1.8 with the shipped `strict-tidy.yaml` did not flag this block (observation, not a research measurement), so it is `bad-behavior`: it passes the gate and is wrong. The harness never runs it.

```cpp
// bad-behavior slug=signal_println_bad std=23
#include <csignal>
#include <cstdlib>
#include <print>

namespace {

void on_signal(int /*signal*/) {
    std::println("bye");
    std::exit(0);
}

} // namespace

auto main() -> int {
    static_cast<void>(std::signal(SIGINT, on_signal));
    return EXIT_SUCCESS;
}
```

## Mistakes a model makes with command-line programs

1. Calls `std::exit`, `std::quick_exit` or `_Exit` from deep code, so destructors and flushes are skipped (measured above).
2. Writes results and diagnostics both to `std::cout`, or uses `std::cerr` for normal output.
3. Lets a parse exception escape `main` instead of using the parser's own handler or a catch.
4. Assumes CLI11 exits with 2 on a usage error. It uses its own codes, and 105 for a validation error (measured).
5. Returns a negative code or one above 255, which an exit status cannot carry (unverified here).
6. Puts a global flag registry in a library.
7. Does real work in a signal handler.

## When the project's rules differ

A project that already chose a parser, a logging stack or an exit-code scheme wins. If it uses cxxopts, Boost.Program_options, absl flags or a hand-written parser, use that, and do not add CLI11 beside it. If it documents its exit codes, map your errors to those codes and do not apply the `2` shown here. A project that bans exceptions or `<print>` decides how errors reach `main` and how output is written. What stays fixed for code you write or change: results go to stdout and diagnostics to stderr, `main` is the one place that picks the exit code, no handler does more than set a flag, and every suppression carries a reason as [cpp-antipatterns.md](cpp-antipatterns.md) requires. Report an existing pattern that breaks these, such as a `std::exit` deep in the code, and leave it unless the task is to fix it. Never edit a project configuration to make a check pass.
