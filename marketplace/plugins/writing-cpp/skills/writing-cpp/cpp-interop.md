# C++ interop: casts, aliasing, extern "C" and ownership across a boundary

Two boundary mistakes pass the tools the research ran on 2026-10-19. First, `-Wstrict-aliasing` (g++ 16.2.1, `-Wall -Wextra -O2`) caught a direct pointer cast and a dereference, and said nothing about a function that takes a `float*` and an `int*` and writes through both. Second, clang-tidy 22.1.8 `bugprone-exception-escape` flagged a `noexcept` function that throws, and missed a plain throw out of an `extern "C"` function. So the gate does not enforce "no exception crosses the C boundary" or "no two pointers alias a typed object". Both are rules you apply by hand, with `// INVARIANT:` comments where the language checks nothing.

The runtime results of three crashing programs in the research were withdrawn: an uncaught exception in `main`, a `noexcept` throw out of `extern "C"`, and a strict-aliasing test. This document keeps them **UNVERIFIED** and shows only compile-time diagnostics for them. No block here that aborts or violates aliasing is run.

## The two tool gaps

An exception that leaves an `extern "C"` function enters a caller that has no exception model. From C, Rust or Python that is undefined behavior by the language rules. The compiler gives no warning. The research compiled the plain form clean at `-Wall -Wextra`. Its runtime behavior is UNVERIFIED because the run was withdrawn.

Adding `noexcept` turns the throw into `std::terminate`, and then the tools speak up. g++ 16.2.1 prints `warning: 'throw' will always call 'terminate' [-Wterminate]`, which is a verified compile-time diagnostic. On this block clang++ 22.1.8 also warned (`-Wexceptions`: `'run_job' has a non-throwing exception specification but can still throw`), and `bugprone-exception-escape` flagged `run_job` (observations on 2026-10-19). The harness compiles this block with `-Werror`, so it fails the compiler layer.

```cpp
// bad-gate gate=compiler slug=noexcept_throw_bad
#include <stdexcept>

extern "C" int run_job(int mode) noexcept {
    if (mode != 0) {
        throw std::runtime_error("boom");
    }
    return 0;
}
```

Without `noexcept`, the same function compiles clean. In the research, `bugprone-exception-escape` flagged only `main`, not this function. The harness passes this block through format, both compilers and clang-tidy with the shipped `strict-tidy.yaml`, and it is not run.

```cpp
// bad-behavior slug=extern_c_throw_bad
#include <stdexcept>

extern "C" int run_job(int mode) {
    if (mode != 0) {
        throw std::runtime_error("boom");
    }
    return 0;
}
```

The fix is a catch-all at the boundary that maps every error to a code. Every `extern "C"` function you write catches everything. This is a judgment rule, because no check requires it. The block below is real and the harness runs it.

```cpp
// good slug=boundary_catch_good
#include <exception>
#include <new>
#include <stdexcept>

namespace {

struct Job {
    int mode;
};

void run(const Job& job) {
    if (job.mode < 0) {
        throw std::invalid_argument("negative mode");
    }
}

} // namespace

extern "C" int job_run(const Job* job) noexcept {
    if (job == nullptr) {
        return -1;
    }
    try {
        run(*job);
        return 0;
    } catch (const std::bad_alloc&) {
        return -2;
    } catch (const std::exception&) {
        return -3;
    } catch (...) {
        return -4;
    }
}

auto main() -> int {
    const Job bad{-1};
    const Job fine{1};
    return job_run(&bad) == -3 && job_run(&fine) == 0 && job_run(nullptr) == -1 ? 0 : 1;
}
```

The `catch (...)` returns a code. The suppression rules in [cpp-antipatterns.md](cpp-antipatterns.md) allow a catch-all that translates the error at a boundary and forbid one that swallows it.

The second gap is aliasing. Reading an object through a pointer of an unrelated type breaks the strict aliasing rule. g++ `-Wall -Wextra -O2` warned `dereferencing type-punned pointer will break strict-aliasing rules [-Wstrict-aliasing]` on the direct form below, and clang-tidy `cppcoreguidelines-pro-type-reinterpret-cast` also flagged it. The shipped `strict-tidy.yaml` turns that tidy check off, so under the shipped baseline the INVARIANT rule and `check_suppressions.sh` are the guard.

```cpp
// bad-behavior slug=punned_deref_bad
#include <cstdint>

namespace {

auto bits_of(float value) -> std::uint32_t {
    return *reinterpret_cast<std::uint32_t*>(&value);
}

} // namespace

auto main() -> int {
    return bits_of(1.0F) == 0x3f800000U ? 0 : 1;
}
```

The research measured the warning at `-O2`. On this block, g++ 16.2.1 with `-Wall -Wextra` printed the warning at `-O2` and printed nothing at `-O1`, and clang++ 22.1.8 printed nothing at `-O2` (observations on 2026-10-19, not research measurements).

The doc harness compiles at `-O1`, so the block passes its gate. That is why it is `bad-behavior` and not `bad-gate`: it is gate-clean in the harness and still wrong. It carries no `// INVARIANT:` line, and `check_suppressions.sh` reports `missing-invariant` on the cast line (exit 1, same observation date). The harness never runs it.

The function below compiled with no warning at `-O2 -Wall -Wextra`, and g++ 16.2.1 printed none on this block either. Called with both pointers aimed at one `int`, the optimizer may assume `*i` is unchanged after the write through `f`. The runtime result is UNVERIFIED because that run was withdrawn.

```cpp
// bad-behavior slug=two_pointer_alias_bad
namespace {

auto write_both(float* f, int* i) -> int {
    *i = 1;
    *f = 2.0F;
    return *i;
}

} // namespace

auto main() -> int {
    float number = 0.0F;
    int count = 0;
    return write_both(&number, &count) == 1 ? 0 : 1;
}
```

The static gate is not enough here. Use the replacements in the next section so the aliasing never arises. UBSan does not cover strict-aliasing violations either, so there is no tier that catches this.

## The cast ladder

Pick the weakest tool that does the job, and every rung down needs more justification.

1. **No cast.** Change the type, or use an overload or a template.
2. **`static_cast`** for a conversion the type system understands. It is silent by design, so it does not make a narrowing conversion safe. Check the range first.
3. **`std::bit_cast<T>(x)`** (C++20) to reinterpret an object's bytes as another trivially copyable type of the same size. No check flags it and it needs no comment. It is `constexpr`.
4. **`std::memcpy`** into an object of the target type, to read a value out of a byte buffer. It needs `// INVARIANT:` directly above it.
5. **`const_cast`** and **`reinterpret_cast`**. Each needs `// INVARIANT:` directly above it. `cppcoreguidelines-pro-type-const-cast` flags a cast that removes `const`, and the shipped baseline leaves that check on.
6. **C-style casts.** Never. `-Wold-style-cast` in the shipped warnings finds them.

The rule that governs this ladder is suppression rule 4 in [cpp-antipatterns.md](cpp-antipatterns.md), which defines the `// INVARIANT:` comment. The comment names what must be true and who guarantees it, not the mechanism. It goes on the line directly above the cast.

`check_suppressions.sh` checks that the comment exists on the line above and cannot check that it is true. A `NOLINTNEXTLINE` placed between the comment and the cast makes the script report `missing-invariant`.

This `const_cast` removes `const` from a parameter, and `cppcoreguidelines-pro-type-const-cast` fails it under the shipped tidy file. The harness checks that only the tidy layer fails.

```cpp
// bad-gate gate=tidy slug=const_cast_bad
#include <string>

namespace {

void shout(const std::string& text) {
    auto& mutable_text = const_cast<std::string&>(text);
    mutable_text += "!";
}

} // namespace

auto main() -> int {
    std::string text = "hi";
    shout(text);
    return text.size() == 3 ? 0 : 1;
}
```

Change the signature instead: take `std::string&` when the function modifies its argument.

## memcpy, bit_cast and start_lifetime_as

Read a value out of a buffer with `std::memcpy` or `std::bit_cast`. Never cast a `char*` buffer to `T*` and dereference it. The research compiled both forms clean, and they agreed on `0x3f800000` for `1.0F`.

The block below checks that agreement. The `memcpy` has an `// INVARIANT:` line above it. The harness runs it, and `check_suppressions.sh` exits 0 on it (see the next section).

```cpp
// good slug=bit_cast_memcpy_good
#include <bit>
#include <cstdint>
#include <cstring>

auto main() -> int {
    const float value = 1.0F;
    const auto by_cast = std::bit_cast<std::uint32_t>(value);
    std::uint32_t by_copy = 0;
    // INVARIANT: both objects are 4 bytes, trivially copyable, and do not overlap.
    std::memcpy(&by_copy, &value, sizeof by_copy);
    return by_cast == 0x3f800000U && by_copy == by_cast ? 0 : 1;
}
```

`std::start_lifetime_as<T>(p)` (C++23) gives typed access to bytes you did not construct as a `T`. The research compiled and ran it with g++ 16.2.1 and with clang++ 22.1.8 using libstdc++ 16. The cppreference compiler-support page lists GCC 16 and MSVC 19.51 and no Clang entry, and with libc++ it is UNVERIFIED. The harness cannot count on it on every toolchain, so the block is `illustrative`.

```cpp
// illustrative slug=start_lifetime_as_sample std=23
#include <array>
#include <cstddef>
#include <cstdint>
#include <memory>

alignas(std::uint32_t) std::array<std::byte, 8> buffer{};
auto* number = std::start_lifetime_as<std::uint32_t>(buffer.data());
```

Three more rules from the research:

- Honour alignment. Use `alignas` on the buffer. `std::assume_aligned` is a promise the compiler trusts, so a false promise is undefined behavior. Do not assume a `void*` is aligned for `T`; `memcpy` out of it.
- `std::launder` is for reusing storage after placement `new` of a type that has `const` or reference members. It is not a general fix for a bad cast. Placement `new` needs `// INVARIANT:` directly above it.
- `volatile` is for memory-mapped I/O. It is not a synchronization primitive. Use `std::atomic` for threads, as [cpp-concurrency.md](cpp-concurrency.md) says. A model that adds `volatile` to "make it thread safe" has added a bug.

## Endianness

Use `std::endian` and `std::byteswap` for portable wire code, and never `htonl` macros. On this machine `std::endian::native == std::endian::little` was true, and `std::byteswap(0x01020304)` gave `0x04030201`. Writing a struct to disk or a socket also writes its padding and the host's byte order. `#pragma pack` then makes a reference to a packed member unaligned. Serialize each field.

```cpp
// good slug=byteswap_good std=23
#include <bit>
#include <cstdint>

auto main() -> int {
    constexpr std::uint32_t wire = 0x01020304U;
    constexpr std::uint32_t swapped = std::byteswap(wire);
    constexpr bool little = std::endian::native == std::endian::little;
    return swapped == 0x04030201U && little ? 0 : 1;
}
```

The block assumes a little-endian host, which this machine is. On a big-endian host the harness result would differ, and the test of `native` is the point of the block.

## C ABI wrappers and ownership

A stable boundary is `extern "C"` functions over opaque handles, plain-old-data structs, explicit sizes and an integer error code. Never pass `std::string`, `std::vector`, references, exceptions or classes with virtual functions across it. Check `static_assert(std::is_standard_layout_v<T>)` on every struct that crosses. Expose `typedef struct Foo Foo;` in the header and keep the layout private so an ABI change does not break callers.

The research asked four questions of every boundary, null, alignment, lifetime and ownership, and answered them for C++:

- **Null.** C callers pass `NULL`. Check pointers at the entry point and return an error code.
- **Alignment.** Do not assume a `void*` buffer is aligned for `T`. `memcpy` out of it.
- **Lifetime.** Do not retain a borrowed `const char*`. Copy it, or document that the callee never stores it. A `const char*` from `std::string::c_str()` is dead when the string dies.
- **Ownership.** The side that allocates frees. Provide `foo_free`. Never `free()` a pointer returned by `new`, and never `delete` one from `malloc`. On the receiving C++ side, hold the handle in `std::unique_ptr<Foo, decltype(&foo_free)>`.

The block below is a wrapper with those rules. The creation function hands out an owning raw pointer with `release()`, and the free function takes it back into a `unique_ptr`, so no `new` or `delete` appears. The harness runs it.

```cpp
// good slug=c_abi_handle_good
#include <memory>
#include <type_traits>

namespace {

struct Counter {
    int value;
};

static_assert(std::is_standard_layout_v<Counter>);

} // namespace

extern "C" {

Counter* counter_new() noexcept {
    return std::make_unique<Counter>(Counter{0}).release();
}

int counter_bump(Counter* handle) noexcept {
    if (handle == nullptr) {
        return -1;
    }
    handle->value += 1;
    return handle->value;
}

void counter_free(Counter* handle) noexcept {
    const std::unique_ptr<Counter> owner{handle};
}

} // extern "C"

auto main() -> int {
    const std::unique_ptr<Counter, decltype(&counter_free)> counter{counter_new(), &counter_free};
    return counter_bump(counter.get()) == 1 && counter_bump(nullptr) == -1 ? 0 : 1;
}
```

Mistakes a model makes at a boundary by default, from the research:

1. Lets an exception leave an `extern "C"` function, with no compiler warning.
2. Passes `std::string`, `std::vector`, `bool` or a class by value across a C ABI, or assumes `sizeof(long)` or `sizeof(wchar_t)`.
3. Parses a buffer with `reinterpret_cast` and a dereference, or `memcpy`s into a type that is not trivially copyable.
4. Frees across allocators: `delete` of a pointer created in another module, or mixed C runtimes on Windows.
5. Marks things `volatile` to make them thread safe.
6. Ignores endianness and struct padding when writing structs to disk or sockets.
7. Stores a `const char*` from `c_str()` after the string dies.
8. Calls Python from a C++ thread without holding the GIL when binding with pybind11 or nanobind. Releasing the GIL (`nb::gil_scoped_release`) around long C++ work is the point of such a binding. UNVERIFIED as code, because no binding was built.

## Checking your INVARIANT comments

Run `check_suppressions.sh` from the skill directory on the files you wrote. Exit 0 means clean, 1 means findings and 2 means it could not run. It reports `missing-invariant` for a `reinterpret_cast`, `const_cast`, `memcpy` or placement `new` with no `// INVARIANT: <reason>` on the line directly above.

Run on 2026-10-19 on temporary files outside the repository, with clang-tidy 22.1.8 available:

| File | Result |
| --- | --- |
| The `bit_cast_memcpy_good` block, with `// INVARIANT:` above the `memcpy` | exit 0, no output |
| The same block with the `// INVARIANT:` line removed | exit 1, `missing-invariant` on the `memcpy` line |
| `// INVARIANT:` above a `reinterpret_cast` | exit 0 |
| `// INVARIANT:`, then `// NOLINTNEXTLINE(cppcoreguidelines-pro-type-reinterpret-cast): reason`, then the cast | exit 1, `missing-invariant` on the cast line |

The script cannot tell that the invariant is true. Judge that yourself: name who guarantees it, and prefer `std::bit_cast`, `std::span` and `std::unique_ptr` so the comment is not needed.

## Language bindings

Local Python here was 3.15.0. No binding was built in the research, so every code claim in this section is **UNVERIFIED** and the versions are the ones the research recorded.

- **Python.** nanobind 3.1.0 for new code: BSD-3-Clause, small and fast output, Stable ABI from Python 3.12 per its README, CMake minimum 3.15. pybind11 3.1.0 has wider compiler support and PyPy, for CPython 3.9 and later, CMake minimum 3.15. cppyy 3.5.0 gives dynamic bindings with no build step.
- **Rust.** `cxx` 1.0.205 is a safe bridge with shared types that owns `String`, `Vec` and `UniquePtr`. `bindgen` 0.73.2 generates Rust from a C header. `cbindgen` 0.29.4 emits a C header from Rust. `autocxx` 0.29.1 had its last release on 2025-03-03 and is stale: do not recommend it. cxx is documented to wrap C++ exceptions only for functions declared `-> Result<T>`. That is UNVERIFIED here, because Cargo could not run (the toolchain manager had no Rust version set).

## When the project's rules differ

A project's own boundary conventions win: its handle types, error-code scheme, binding library, ownership macros, wrapper naming and ABI policy. Follow them, and do not replace them with the shapes above. An existing project cast, `volatile` use or `extern "C"` function that lets an exception escape is reported, and left alone unless the task is to fix it. A project's own `.clang-tidy` may enable or disable the cast checks, and a project's own exception policy decides how errors cross the boundary.

What stays fixed for code you write or change: every `reinterpret_cast`, `const_cast`, `memcpy` and placement `new` carries `// INVARIANT:` directly above it, no exception leaves an `extern "C"` function, and you never edit a project configuration to make a check pass. Report which configuration governed the run.
