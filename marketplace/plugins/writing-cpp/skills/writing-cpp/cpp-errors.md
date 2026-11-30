---
example_cpp_std: "23"
---

# C++ error handling, exceptions and contracts

clang-tidy exits 0 when it only warns. Measured on clang-tidy 22.1.8: `--warnings-as-errors='*'` gave exit 1 on a file with findings, and the same run without it gave exit 0. A gate that runs the checks below without that flag, or without `WarningsAsErrors: '*'` in `.clang-tidy` passes every defect in this document. This document gives the rule for choosing how a function reports failure, the exception policy that decides whether `throw` is allowed at all, and the defects the tools do and do not catch.

The rule depends on three facts: who the caller is, which standard the project declares, and whether the project allows exceptions. Check the build before writing a `throw`. Many C++ projects forbid exceptions, and a model that writes `throw` by default breaks them.

## Pick how a function reports failure

Choose by who the caller is. Take the first row that fits.

| Failure | What to do |
| --- | --- |
| A broken invariant or programmer bug: index out of range, a null that must not be null, a state the type should make impossible | `assert` and terminate. Do not return an error. The caller cannot act on a bug |
| A failure the immediate caller is expected to branch on: parse error, not found, permission denied, validation failure | Return a value. At C++23 return `std::expected<T, E>` where `E` is an enum or a small struct. At C++20 and below use the project's own result type; without one use `std::error_code`, or an optional with an error enum. Use `std::optional<T>` alone only when "absent" is the single failure and needs no reason |
| A rare failure that cannot be handled at the call site and must cross many frames or constructors: allocation failure, deep I/O failure, a constructor that cannot establish its invariant | Throw, where exceptions are allowed. Where they are not, return the error value in the same places and move fallible work out of constructors into a `static create()` factory that returns an `expected` |
| The process boundary, `main` | Catch once, print one line, return nonzero |

The same rule by project type:

| Situation | Policy |
| --- | --- |
| Library, exceptions allowed by the host project | Throw typed exceptions for rare failures and return values for expected ones. Never let an exception cross a C ABI, a plugin boundary or a `noexcept` function |
| Library that may be linked into `-fno-exceptions` code | Do not throw from the public API. Return values and document it |
| Application or CLI | Exceptions are fine for rare failures. One `try` in `main`. Return values for expected failures |
| Game engine, embedded, or any `-fno-exceptions` code | Returned errors only. `assert` for bugs. `std::terminate` or `std::abort` for unrecoverable states, and treat allocation failure as terminate |
| Anything that crosses a C API, FFI or a callback from C | Catch every exception at the boundary and convert it to an error code. An exception that escapes `extern "C"` is undefined or terminates |

### Read the exception policy before you throw

The skill reads a throw ban from three places: `-fno-exceptions` in the build flags, `exceptions = "forbidden"` in an `[[overrides]]` entry of `cpp-conventions.toml`, or a style guide named in `cpp-conventions.toml`. Google's style guide does not permit exceptions (fetched 2026-10-19; it also bans `std::exception_ptr` and `std::nested_exception`). Chromium and LLVM also build with exceptions off, but the research did not re-fetch those two guides, so their wording is **UNVERIFIED**. The absence of any `try` in the tree is a hint and not a rule.

```toml
[[overrides]]
key = "exceptions"
value = "forbidden"
scope = "src/engine/**"
reason = "the engine builds with -fno-exceptions"
```

When none of these sources says either way, the policy is **unknown**. Ask before adding a `throw`. Do not guess from the standard you target. Until the answer arrives, return an error value, which compiles under both policies.

The Core Guidelines prefer exceptions. Their rules are: E.2 throw to signal that a function cannot do its task; E.3 for errors only; E.6 RAII for cleanup; E.12 `noexcept` where a function cannot fail; E.14 use purpose-designed types as exceptions; E.15 throw by value and catch by reference; E.16 destructors, deallocation and `swap` never fail; E.17 do not catch every exception in every function; E.27 use systematic error codes when exceptions are not possible. The research cited the guidelines from memory and did not re-fetch them, so the numbering is **UNVERIFIED**. Treat them as the default for exception-allowed code only.

Third-party options are for projects that already use them. `tl::expected` is a backport for projects stuck below C++23, and must not be mixed with `std::expected`. `absl::Status` and `StatusOr<T>` belong in Google codebases. Boost.LEAF and Boost.Outcome were not installed, so everything about them is **UNVERIFIED**. Reach for none of these when `std::expected<T, enum>` is enough.

## std::expected at C++23

`std::expected` compiled and ran with identical output on g++ 16.2.1 and clang++ 22.1.8 at `-std=c++23 -Wall -Wextra -Wpedantic`. The combinators are `transform`, `and_then`, `or_else` and `transform_error`. Put `[[nodiscard]]` on the functions that return one.

```cpp
// good slug=expected_good
#include <charconv>
#include <cstdint>
#include <expected>
#include <string>
#include <string_view>
#include <system_error>

namespace {

enum class ParseError { empty, not_a_number, out_of_range };

[[nodiscard]] constexpr auto to_string(ParseError error) noexcept -> std::string_view {
    switch (error) {
    case ParseError::empty:
        return "empty input";
    case ParseError::not_a_number:
        return "not a number";
    case ParseError::out_of_range:
        return "out of range";
    }
    return "unknown";
}

[[nodiscard]] auto parse_port(std::string_view text) -> std::expected<std::uint16_t, ParseError> {
    if (text.empty()) {
        return std::unexpected(ParseError::empty);
    }
    unsigned value = 0;
    const char* const begin = text.data();
    const char* const end = begin + text.size();
    const auto [stop, code] = std::from_chars(begin, end, value);
    if (code == std::errc::result_out_of_range || (code == std::errc{} && value > 65535)) {
        return std::unexpected(ParseError::out_of_range);
    }
    if (code != std::errc{} || stop != end) {
        return std::unexpected(ParseError::not_a_number);
    }
    return static_cast<std::uint16_t>(value);
}

} // namespace

auto main() -> int {
    const auto label = parse_port("8080").transform(
        [](std::uint16_t port) { return "port " + std::to_string(port); });
    const auto bad = parse_port("80x");
    const bool ok = label.has_value() && *label == "port 8080" && !bad.has_value() &&
                    to_string(bad.error()) == "not a number" && !parse_port("").has_value() &&
                    !parse_port("70000").has_value();
    return ok ? 0 : 1;
}
```

At C++20 and below with no project result type, return `std::error_code` and put `[[nodiscard]]` on the function. This block is the same parse written for C++20.

```cpp
// good std=20 slug=error_code_good
#include <charconv>
#include <string_view>
#include <system_error>

namespace {

[[nodiscard]] auto parse_count(std::string_view text, int& out) -> std::error_code {
    const char* const begin = text.data();
    const char* const end = begin + text.size();
    const auto [stop, code] = std::from_chars(begin, end, out);
    if (code != std::errc{}) {
        return std::make_error_code(code);
    }
    if (stop != end) {
        return std::make_error_code(std::errc::invalid_argument);
    }
    return {};
}

} // namespace

auto main() -> int {
    int count = 0;
    if (const std::error_code error = parse_count("12", count)) {
        return 1;
    }
    return count == 12 ? 0 : 1;
}
```

A constructor has no return value. Make it private and trivial, and return the object from a factory:

```cpp
// good slug=factory_good
#include <expected>
#include <string>
#include <utility>

namespace {

class Connection {
public:
    [[nodiscard]] static auto create(std::string host) -> std::expected<Connection, std::string> {
        if (host.empty()) {
            return std::unexpected("empty host");
        }
        return Connection(std::move(host));
    }
    [[nodiscard]] auto host() const -> const std::string& { return host_; }

private:
    explicit Connection(std::string host) : host_(std::move(host)) {}
    std::string host_;
};

} // namespace

auto main() -> int {
    const auto good = Connection::create("example.org");
    const auto bad = Connection::create("");
    return good.has_value() && !bad.has_value() && good->host() == "example.org" ? 0 : 1;
}
```

## Discarded error returns

`std::expected` is itself `[[nodiscard]]` in libstdc++ 16 (`class [[nodiscard]] expected`). Discarding a call that returns one warns in both compilers: `-Wunused-result` on g++ and `-Wunused-value` on clang++. Those warnings only exist at `-Wall`, so the gate must build with warnings as errors, which the `gate` preset sets through `CMAKE_COMPILE_WARNING_AS_ERROR`.

```cpp
// bad-gate gate=compiler slug=result_discarded
#include <expected>

namespace {

auto parse(int value) -> std::expected<int, int> {
    if (value < 0) {
        return std::unexpected(value);
    }
    return value;
}

} // namespace

auto main() -> int {
    parse(-1);
    return 0;
}
```

`std::error_code` is not `[[nodiscard]]`, and a function returning it that the caller discards compiles clean on both compilers at `-Wall -Wextra -Wpedantic`. Put `[[nodiscard]]` on every function that returns an error type, or on the error type itself. The tidy result differs by type, and the research did not measure it, so this run did:

- A discarded `std::error_code` from a user function was flagged by `bugprone-unused-return-value` (alias `cert-err33-c`) on clang-tidy 22.1.8 with the shipped config. That check treats `std::error_code`, `std::expected` and similar return types as checked by default.
- A discarded project-defined `enum class Status` return passed the whole gate: no compiler warning and no tidy finding.

So the missing `[[nodiscard]]` is a review item for a custom error enum or struct. `modernize-use-nodiscard` suggests the attribute for const member functions, but it is off in the shipped baseline because it fires on every getter.

```cpp
// bad-behavior slug=enum_dropped
namespace {

enum class Status { ok, failed };

auto open_it() -> Status {
    return Status::failed;
}

} // namespace

auto main() -> int {
    open_it();
    return 0;
}
```

## Exceptions: what the tools catch

The checks below ran on clang-tidy 22.1.8. The blocks that follow show the cases the harness can prove: each fails exactly the layer it names. `bugprone-exception-escape` also flags `main` when an exception can leave it.

| Defect | Check or flag | Fired here |
| --- | --- | --- |
| `throw` inside a `noexcept` function | `bugprone-exception-escape`; g++ `-Wterminate`; clang++ `-Wexceptions` | Yes, all three |
| A throwing destructor (implicitly `noexcept`) | `bugprone-exception-escape`; g++ `-Wterminate`; clang++ `-Wexceptions` | Yes, all three |
| Move constructor or move assignment without `noexcept` | `performance-noexcept-move-constructor` (alias `hicpp-noexcept-move`), `cppcoreguidelines-noexcept-move-operations` | Yes, both |
| `swap` without `noexcept` | `performance-noexcept-swap` | Yes |
| `catch (...) {}` or `catch (T) {}` | `bugprone-empty-catch` | Yes |
| `catch (std::runtime_error e)` | `misc-throw-by-value-catch-by-reference`; g++ `-Wcatch-value=` (on with `-Wall`) | Yes, both |
| `std::runtime_error("x");` with no `throw` | `bugprone-throw-keyword-missing` | Yes |
| A namespace-scope object whose initializer can throw | `bugprone-throwing-static-initialization` (`cert-err58-cpp` is an alias in 22.1.8) | Yes |
| Ignored result of a `[[nodiscard]]` function | `-Wunused-result`, `-Wunused-value`; `bugprone-unused-return-value` | Yes |
| `throw 1` | `hicpp-exception-baseclass` | Yes |
| `throw e;` where `e` is `const std::exception&` | none | No |
| `catch (...)` that logs a generic message and discards the error | none (`bugprone-empty-catch` ignores non-empty bodies) | No |
| Missing `[[nodiscard]]` on a function returning a project error type | none | No |

`cert-err60-cpp` and `bugprone-exception-copy-constructor-throws` exist in 22.1.8 and were not exercised.

### noexcept rules

Mark a move constructor, a move assignment and `swap` `noexcept`. Without it a `std::vector` copies its elements on growth instead of moving them. The research measured this in `rt1.cpp`: after two `emplace_back` calls the vector printed `copy 1` without `noexcept` and `move2 1` with it, and both compilers built it clean. The check is the only gate that sees it.

A destructor is implicitly `noexcept`, and one that throws ends in `std::terminate`. The runtime result of a throwing destructor is **UNVERIFIED**, because the research withdrew every run that ended in `std::terminate`. The compile-time diagnostics are verified, and the block shows them.

```cpp
// bad-gate gate=compiler slug=throw_in_noexcept
#include <stdexcept>

namespace {

void stop() noexcept {
    throw std::runtime_error("boom");
}

} // namespace

auto main() -> int {
    stop();
    return 0;
}
```

The same defect with the throw one call away has no compiler warning. Only the tidy check sees it:

```cpp
// bad-gate gate=tidy slug=exception_escape_bad
#include <stdexcept>

namespace {

void fail() {
    throw std::runtime_error("boom");
}

void run() noexcept {
    fail();
}

} // namespace

auto main() -> int {
    run();
    return 0;
}
```

```cpp
// bad-gate gate=tidy slug=move_without_noexcept
#include <utility>
#include <vector>

namespace {

class Big {
public:
    Big() = default;
    Big(const Big&) = default;
    auto operator=(const Big&) -> Big& = default;
    Big(Big&& other) : data_(std::move(other.data_)) {}
    auto operator=(Big&& other) -> Big& {
        data_ = std::move(other.data_);
        return *this;
    }
    ~Big() = default;

private:
    std::vector<int> data_;
};

} // namespace

auto main() -> int {
    std::vector<Big> items;
    items.emplace_back();
    return items.size() == 1 ? 0 : 1;
}
```

Never let an exception leave a thread entry point, a callback passed to C, an `extern "C"` function, or a callable passed to a parallel algorithm. The first is `std::terminate` by the standard, and the runtime result is **UNVERIFIED**.

### Catching

Throw by value and catch by reference to `const`. Derive error types from `std::runtime_error`, `std::logic_error` or `std::system_error` for OS errors, and never throw a string or an int. Inside a handler, rethrow with `throw;`, which keeps the dynamic type. `throw error;` copies the static type and slices it (see the next section). `std::system_error(errno, std::generic_category(), message)` gives the operating system message for free, which is better than formatting `strerror` by hand.

```cpp
// bad-gate gate=compiler slug=catch_by_value_bad
#include <stdexcept>

namespace {

void risky() {
    throw std::runtime_error("boom");
}

} // namespace

auto main() -> int {
    try {
        risky();
    } catch (std::runtime_error error) {
        return 0;
    }
    return 1;
}
```

```cpp
// bad-gate gate=tidy slug=empty_catch_bad
#include <stdexcept>

namespace {

void risky() {
    throw std::runtime_error("boom");
}

} // namespace

auto main() -> int {
    try {
        risky();
    } catch (...) {
    }
    return 0;
}
```

```cpp
// bad-gate gate=tidy slug=throw_missing_bad
#include <stdexcept>

namespace {

void check(int value) {
    if (value < 0) {
        std::runtime_error("negative");
    }
}

} // namespace

auto main() -> int {
    check(1);
    return 0;
}
```

```cpp
// bad-gate gate=tidy slug=static_init_bad
#include <map>
#include <string>

namespace {

const std::map<std::string, int> kTable{{"a", 1}};

} // namespace

auto main() -> int {
    return kTable.size() == 1 ? 0 : 1;
}
```

`catch (...)` is acceptable only when the body rethrows, wraps with `std::throw_with_nested`, or translates the error at a boundary. A `catch (...)` that logs and continues is the defect, and `bugprone-empty-catch` does not see it. The default option `IgnoreCatchWithKeywords` in the shipped config is `TODO;FIXME;expected`, so an empty handler holding one of those words in a comment also passes.

### Errors no tool catches

These compile clean through the whole gate. The research measured each. Each block below is marked `bad-behavior` with no sanitizer, so the doc-example harness compiles it and puts it through format, both compilers with warnings as errors, and clang-tidy, and requires all three to pass. The harness never runs these blocks, because no sanitizer reports these defects and a program runs only when a sanitizer can fail it with an exit code.

`throw error;` inside a handler slices the exception to `std::exception`. The outer `catch (const MyError&)` is skipped. The research measured `sliced to: St9exception` against `caught MyErr (throw;)`. No compiler or tool flagged it. A reviewer has to look for `throw <identifier>;` inside a `catch`.

```cpp
// bad-behavior slug=slicing_bad
#include <exception>
#include <stdexcept>

namespace {

class MyError : public std::runtime_error {
public:
    using std::runtime_error::runtime_error;
};

void inner() {
    throw MyError("mine");
}

auto run() -> int {
    try {
        try {
            inner();
        } catch (const std::exception& error) {
            throw error;
        }
    } catch (const MyError&) {
        return 0;
    } catch (const std::exception&) {
        return 1;
    }
    return 2;
}

} // namespace

auto main() -> int {
    return run();
}
```

A `catch (...)` that prints and continues swallows the error:

```cpp
// bad-behavior slug=swallow_log_bad
#include <cstdio>
#include <stdexcept>

namespace {

void risky() {
    throw std::runtime_error("boom");
}

} // namespace

auto main() -> int {
    try {
        risky();
    } catch (...) {
        std::puts("something failed");
    }
    return 0;
}
```

`*result` on an empty `std::expected` is undefined behavior. The research observed it read the error value as if it were the success value at `-O2`, and abort under `-D_GLIBCXX_ASSERTIONS`, in runs it later withdrew. The runtime result is **UNVERIFIED**. Neither UBSan nor `bugprone-unchecked-optional-access` covers `expected` in the run here. The block compiles clean. Check `has_value()` first, use `value_or`, or call `.value()` where exceptions are allowed.

```cpp
// bad-behavior slug=expected_deref_bad
#include <expected>

namespace {

auto fails() -> std::expected<int, int> {
    return std::unexpected(7);
}

} // namespace

auto main() -> int {
    const auto result = fails();
    return *result;
}
```

Enable `_GLIBCXX_ASSERTIONS` for libstdc++ debug and test builds, or `_LIBCPP_HARDENING_MODE` for libc++. The libc++ macro name is **UNVERIFIED**, because libc++ is not installed here. The build document names the flags.

## Context for an error chain

With exceptions allowed, wrap with `std::throw_with_nested` inside a `catch (...)` and walk the chain with `std::rethrow_if_nested`. The research ran this on both compilers and printed `error: loading config /nonexistent/app.toml [ctx.cpp:25]` and `  caused by: open /nonexistent/app.toml: No such file or directory`. A defaulted `std::source_location` parameter captures the caller's location, which is the cheap alternative to a backtrace.

This pattern needs exceptions and is banned by Google style. In a no-exceptions codebase the equivalent is an error struct holding a context string, or a vector of strings appended at each `or_else` hop. The research did not build that example.

```cpp
// good slug=context_chain_good
#include <cerrno>
#include <exception>
#include <source_location>
#include <stdexcept>
#include <string>
#include <system_error>

namespace {

class ContextError : public std::runtime_error {
public:
    explicit ContextError(const std::string& message,
                          std::source_location where = std::source_location::current())
        : std::runtime_error(message + " [line " + std::to_string(where.line()) + "]") {}
};

[[noreturn]] void read_file(const std::string& path) {
    throw std::system_error(ENOENT, std::generic_category(), "open " + path);
}

void load_config(const std::string& path) {
    try {
        read_file(path);
    } catch (...) {
        std::throw_with_nested(ContextError("loading config " + path));
    }
}

auto chain_length(const std::exception& error) -> int {
    try {
        std::rethrow_if_nested(error);
    } catch (const std::exception& inner) {
        return 1 + chain_length(inner);
    } catch (...) {
        return 1;
    }
    return 1;
}

} // namespace

auto main() -> int {
    try {
        load_config("/nonexistent/app.toml");
    } catch (const std::exception& error) {
        return chain_length(error) == 2 ? 0 : 1;
    }
    return 1;
}
```

## Stack traces

`<stacktrace>` compiles with g++ 16.2.1 and clang++ 22.1.8 and needs `-lstdc++exp` with libstdc++ 16. Without it the link fails with `undefined reference to std::__stacktrace_impl::_S_current`. With it both compilers printed frames, but symbol names depend on debug info and the output was limited. `__cpp_lib_stacktrace` is 202011 on both. The library was `-lstdc++_libbacktrace` before GCC 14; that name is from memory and **UNVERIFIED**. Capture a trace in a crash or terminate handler, or where you log an unexpected error. Do not capture one for every thrown exception on a hot path, since it costs microseconds.

## RAII and scope guards

Cleanup belongs in a destructor, not in a `catch` or a trailing call. Own a resource with a class whose destructor releases it. The destructor must not throw, because it is `noexcept`. `<experimental/scope>` (Library Fundamentals TS v3) provides `std::experimental::scope_exit` in libstdc++ 16 and ran with both compilers, but it is not in C++23 or C++26. Prefer a small RAII class. Use `scope_exit` or `gsl::finally` only to wrap a C API handle once, and never let its lambda throw.

## Exception safety

State which guarantee a function gives. The basic guarantee keeps invariants and leaks nothing when an exception leaves. The strong guarantee also leaves the program state unchanged, as if the call never happened. The no-throw guarantee never throws, and is what `noexcept` promises. Destructors, deallocation functions and `swap` give the no-throw guarantee. A common way to give the strong guarantee is to do the throwing work on a copy and then commit with a `noexcept` swap or move. These definitions are standard C++ terms and the research did not measure them.

## assert and contracts

`assert` documents internal invariants and nothing else. Under `-DNDEBUG` the condition is not evaluated at all, and many Release builds define `NDEBUG`. So never put a side effect in an `assert` and never use it to validate user input. For a check that must stay in production, write `if (!condition) { std::abort(); }`, or a project `CHECK` macro that logs and calls `std::abort()`. `bugprone-assert-side-effect` flags `assert(count++ == 0)`:

```cpp
// bad-gate gate=tidy slug=assert_side_effect_bad
#include <cassert>

auto main() -> int {
    int count = 0;
    assert(count++ == 0);
    return 0;
}
```

The abort behavior of a failing `assert`, and the removal of the check under `NDEBUG`, were observed by the research and then withdrawn with the other aborting runs, so both are **UNVERIFIED** as run results. The standard states both.

Contracts (P2900) are in C++26, which WG21 approved in March 2026. GCC 16.2.1 supports them: `-std=c++26` defines `__cpp_contracts 202502L` and `__cpp_lib_contracts 202502L`. Clang 22.1.8 does not: `-fcontracts` is an "unknown argument" and `__cpp_contracts` is not defined. These facts were verified at compile time on 2026-10-19. The compile-time rules that a model gets wrong:

```text
// g++ 16.2.1, -std=c++26. This compiles:
int divide(const int a, const int b) pre(b != 0) post(r : r * b <= a);

// A non-const by-value parameter used in a postcondition is an error:
//   a value parameter used in a postcondition must be const

// Linking contract code needs the library that holds the default handler:
//   undefined reference to handle_contract_violation(std::contracts::contract_violation const&)
// Add -lstdc++exp to the link flags. With it the program links.
```

The runtime behavior of the four evaluation semantics (`ignore`, `observe`, `enforce`, `quick_enforce`, chosen with `-fcontract-evaluation-semantic=`) and whether `-DNDEBUG` disables contracts are **UNVERIFIED**, because those runs aborted and were withdrawn. Do not adopt contracts in portable code yet: clang 22 lacks them, and MSVC support is unknown. Use `assert` for internal invariants. Do not use `[[assume]]`.

## Behavior under -fno-exceptions

The research verified two compile-time facts. `throw` is an error: g++ prints `exception handling disabled, use '-fexceptions' to enable` and clang++ prints `cannot use 'throw' with exceptions disabled`. `try` and `catch` are also errors, so a header with a `try` will not build into such a project. The research also observed `vector::at` out of range and `expected::value()` on an error aborting under `-fno-exceptions`. Those runs were withdrawn, so both are **UNVERIFIED**. Prefer `has_value()` and `value_or` there.

## What a model gets wrong by default

1. Writes `throw` where the build uses `-fno-exceptions` or the style guide bans it. Check first.
2. Returns `bool` or `int` for failure with no reason, or returns `std::error_code` or a custom error type without `[[nodiscard]]`.
3. Uses `std::optional` where the caller needs the reason, or `std::expected` for a bug that should assert.
4. Calls `.value()` or `*` on an `expected` or `optional` with no check.
5. Writes `catch (std::exception e)`, `catch (...) {}` and `throw e;` inside a handler.
6. Omits `noexcept` on move operations and `swap`.
7. Throws from a destructor, or calls throwing code in one without a `try`.
8. Puts a side effect in `assert`, or uses `assert` for runtime input, then ships with `NDEBUG`.
9. Reaches for `boost::leaf`, Outcome or a hand-rolled error hierarchy when `std::expected<T, enum>` is enough.
10. Throws strings or ints.
11. Writes `pre` and `post` and assumes clang accepts them, or writes `post(r: ...)` with a non-const value parameter.
12. Forgets `-lstdc++exp` for `std::stacktrace` and for contracts.
13. Lets an exception escape a callback passed to C, a thread entry point or an `extern "C"` function.

## Running the checks

Run clang-tidy so that a finding fails the run. Either of these works, and the gate needs one of them:

```bash
clang-tidy -p build --quiet --warnings-as-errors='*' src/file.cpp
```

```yaml
WarningsAsErrors: '*'
```

## When the project's rules differ

A project's own exception policy, declared standard, `.clang-tidy`, `.clang-format` or style guide replaces the defaults here, except for the rules that always apply. No swallowed `catch (...)` always applies, whatever the policy. The error rule changes with the standard: below C++23, use the project's own result type, then `std::error_code`, then an optional with an error enum. If the project bans exceptions, every row of the table that says throw becomes a returned error, and `try`, `catch`, `throw` and `std::nested_exception` leave the code you write. If the policy is unknown, ask. An existing `throw` in a no-exceptions project, a missing `[[nodiscard]]` or a bare `catch (...)` is reported once and left alone, and it is not copied into new code. Never edit a project's `.clang-tidy` or flags so that a check passes.
