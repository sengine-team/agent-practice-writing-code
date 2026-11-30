# C++ versions, standards, and the compiler floor

Write new C++ for C++20, use C++23 only where the declared compilers and standard library allow it, and never raise a standard a project already declares. A green build proves little about portability. On 2026-10-19, libstdc++ 16 (g++ 16.2.1) still ships `std::auto_ptr`, `std::random_shuffle` and `std::bind1st`, which C++17 removed, and it only warns. The standard is one axis and the compiler plus library version is another, and they move independently.

All dates are 2026-10-19. "Measured" means the research ran it on g++ 16.2.1, g++ 15.3.0, clang++ 22.1.8 (with libstdc++ 16) or the `dev-base:noble` container (g++ 13.3.0). MSVC, Apple Clang and libc++ were not available; their data comes from cppreference tables and vendor pages. Cells marked **UNVERIFIED** could not be confirmed.

## Pick the standard

| Situation | Rule |
| --- | --- |
| New project, no constraint | C++20 floor. Use C++23 when the declared compilers allow it. Do not default to `c++2c`. |
| C++23 is allowed when | GCC 14 or later, Clang 18 or later with libc++ 18 or later (or libstdc++ 14), or MSVC toolset 14.50 with `/std:c++latest`. For Apple Clang, assume Xcode 16.3 or later and check `<print>` and `<flat_map>`. |
| The project declares a standard | Keep it. A declared lower standard wins. Never raise the standard to use a feature. Write for the declared standard and guard optional newer paths with feature-test macros. Suggest the bump in prose; do not make it silently. |
| The project declares nothing | Read `CMAKE_CXX_STANDARD` and `cxx_std_*`, the `-std=` flag in `compile_commands.json`, `.clang-tidy` and the CI files. If there is still nothing, assume C++17 for existing code and ask before using C++20 features. This is a judgment call; say so. |
| C++26 (`-std=c++2c`) | Experiments and GCC-16-only code. Not for a library other people build. |
| No `-std` flag | Do not rely on the default. g++ 16 defaults to gnu++20, g++ 15 and earlier to gnu++17, and clang++ 22 to gnu++17 (all measured). Always pass an explicit standard. |
| Flag spelling | GCC and Clang: `-std=c++20`, `c++23`, `c++26`; `c++2c` is also accepted (measured on g++ 16.2.1 and 15.3.0). MSVC: `/std:c++20`, `/std:c++latest`, `/std:c++23preview`. |

The first rows are the default. The declared-standard rows are the rule that overrides them.

## What to avoid under a lower declared standard

Under a declared C++17, avoid every feature the table below marks C++20 or C++23. The measured proof: a file using `std::integral`, designated initializers, `operator<=>` and `std::span` fails with `-std=c++17 -Wall -Wextra -Werror` on g++ 16.2.1 (`'std::integral' has not been declared`), g++ 15.3.0 and clang++ 22.1.8 (`no type named 'integral' in namespace 'std'`), and passes with `-std=c++20`.

```cpp
// bad-gate gate=compiler std=17 slug=concepts_at_17
#include <concepts>

namespace {

template <std::integral T> auto twice(T value) -> T {
    return value + value;
}

} // namespace

auto main() -> int {
    return twice(0);
}
```

Designated initializers alone only warn under C++17 on GCC and Clang, because both accept them as an extension. A `-Werror` build fails on the concept first, so do not rely on `-std=c++17` to flag them. Adding `-pedantic-errors` should; the research did not run that.

Under a declared C++14, the research measured nothing. The feature table and the API research mark structured bindings, inline variables and `std::string_view` as C++17, so avoid those, and everything the table marks C++20 or later. Treat any further C++14 rule as **UNVERIFIED**. The two blocks below only show that code in the declared style passes the strict gate.

```cpp
// good std=17 slug=c17_style
#include <cstddef>
#include <optional>
#include <string_view>

namespace {

inline constexpr std::size_t kLimit = 8;

auto first_word(std::string_view text) -> std::optional<std::string_view> {
    const auto end = text.find(' ');
    if (text.empty()) {
        return std::nullopt;
    }
    return text.substr(0, end);
}

} // namespace

auto main() -> int {
    const auto word = first_word("hello world");
    return (word.has_value() && word->size() < kLimit) ? 0 : 1;
}
```

```cpp
// good std=14 slug=c14_style
#include <memory>

namespace {

struct Widget {
    int size;
};

} // namespace

auto main() -> int {
    const auto widget = std::make_unique<Widget>(Widget{3});
    const auto twice = [](auto value) { return value + value; };
    return twice(widget->size) == 6 ? 0 : 1;
}
```

## Where the standard is today

C++23 is ISO/IEC 14882:2024. The research took that from its brief and did not re-fetch the ISO page, so the number is **UNVERIFIED**.

C++26 technical work is finished. Herb Sutter's March 2026 trip report says "C++26 is complete", with 411 national-body comments resolved and no features added or removed. The feature freeze was June 2025. WG21 N5056 (2026-07-28) says the next 14882 edition is in DIS ballot and on schedule to finish in 2026. The research found no ISO publication date, so write "C++26 (ISO publication pending)". The ISO number (14882:2026?) is **UNVERIFIED**.

C++26 adds static reflection (`^^`, `<meta>`), contracts (`pre`, `post`, `contract_assert`), `template for`, erroneous behavior for uninitialized reads, `= delete("reason")`, pack indexing, `#embed`, placeholder `_`, constexpr exceptions, `std::execution`, `std::inplace_vector`, `<hive>`, `<simd>`, `<linalg>`, `std::function_ref`, `std::copyable_function`, `std::optional<T&>`, `std::indirect` and `std::polymorphic`, and standard-library hardening. It removes `<codecvt>` facets and `wstring_convert`, strstreams, the `shared_ptr` atomic access functions, `allocator::is_always_equal` and the no-argument `basic_string::reserve()`. Trivial relocatability was not adopted.

C++29 work starts at the November 2026 meeting. Nothing from it is usable.

## Compiler and library support

| Toolchain | Latest stable | C++20 | C++23 | C++26 |
| --- | --- | --- | --- | --- |
| GCC | 16.2 (2026-08-07); also 15.3, 14.4, 13.5 | full | language complete in 16 except small items; libstdc++ 16 near complete (measured: `mdspan`, `flat_map`, `print`, `generator`, `stacktrace`, `start_lifetime_as` all present) | reflection (`-freflection`), contracts (`-fcontracts`), expansion statements, erroneous behavior, constexpr exceptions, `inplace_vector`, `optional<T&>`, partial `<simd>` (measured on 16.2.1 with `-std=c++2c`) |
| Clang/LLVM | 23.1.3 (2026-10-06); 22.1.8 (2026-06-16) | full | most; no constexpr `<cmath>`, no extended floats, no `start_lifetime_as` (from a summarizing fetch of the status page) | pack indexing and `#embed` work (measured on 22). Contracts and reflection are absent from 22.1.8 (measured). Clang 23: **UNVERIFIED** |
| MSVC | VS 2026, toolset 14.50 and 14.51 | full | 14.51 has most; two items left for 14.52; `/std:c++23` only arrives with 14.52 previews, so use `/std:c++latest` | no C++26 language |
| Apple Clang | Xcode 26.4 is the latest on Apple's page; no Apple Clang version number is stated. Xcode 27 is **UNVERIFIED** | Xcode 14.3 to 16.3 for most | same range; some libc++ items need Xcode 26 or 26.4 | partial |
| libstdc++ | 16 with GCC 16 | complete | near complete (measured) | experimental `<simd>`, `inplace_vector`, `function_ref`, `copyable_function`, `polymorphic`, `indirect` |
| libc++ | LLVM 22 and 23, not installed here | `jthread` full only in 20; `format` in 17 | gaps: `generator`, `move_only_function`, `start_lifetime_as`, `<spanstream>`, `chunk`/`slide` views, `cartesian_product` | partial |
| MSVC STL | with 14.50 and 14.51 | complete | nearly complete | few papers |

The most common agent mistake is a C++23 library header under a C++20 build, or a facility libc++ lacks. A library floor matters more than a language floor. GCC 13 accepts `-std=c++23` and still has no `<print>`.

Measured on `dev-base:noble` (g++ 13.3.0, Ubuntu 24.04): a file using concepts, designated initializers, `<=>` and `std::span` compiles with both `-std=c++20` and `-std=c++23`. A file that includes `<print>` and `<generator>` fails with `fatal error: print: No such file or directory` under both.

```cpp
// bad-gate gate=compiler slug=expected_at_20
#include <expected>
#include <string>

namespace {

auto parse_digit(char c) -> std::expected<int, std::string> {
    if (c < '0' || c > '9') {
        return std::unexpected{std::string{"not a digit"}};
    }
    return c - '0';
}

} // namespace

auto main() -> int {
    return parse_digit('7').value_or(-1) == 7 ? 0 : 1;
}
```

The same code passes with `-std=c++23`:

```cpp
// good std=23 slug=expected_at_23
#include <expected>
#include <string>

namespace {

auto parse_digit(char c) -> std::expected<int, std::string> {
    if (c < '0' || c > '9') {
        return std::unexpected{std::string{"not a digit"}};
    }
    return c - '0';
}

} // namespace

auto main() -> int {
    return parse_digit('7').value_or(-1) == 7 ? 0 : 1;
}
```

A C++20 baseline that works on the declared compilers looks like this:

```cpp
// good slug=c20_floor
#include <concepts>
#include <span>

namespace {

struct Version {
    int major;
    int minor;
    auto operator<=>(const Version&) const = default;
};

template <std::integral T> auto sum(std::span<const T> values) -> T {
    T total{};
    for (const T value : values) {
        total += value;
    }
    return total;
}

} // namespace

auto main() -> int {
    const int values[] = {1, 2, 3};
    const Version older{.major = 1, .minor = 2};
    const Version newer{.major = 1, .minor = 3};
    return (sum<int>(values) == 6 && older < newer) ? 0 : 1;
}
```

For an optional newer path, test the feature macro, not the header. A header can exist without the feature. The research's example is an older libstdc++ with `<format>` present and `<print>` absent. Include `<version>` first.

```cpp
// good slug=feature_test_guard
#include <string_view>
#include <version> // IWYU pragma: keep

#if defined(__cpp_lib_expected)
#include <expected>
#endif

namespace {

auto describe() -> std::string_view {
#if defined(__cpp_lib_expected)
    return "std::expected is available";
#else
    return "std::expected is not available";
#endif
}

} // namespace

auto main() -> int {
    return describe().empty() ? 1 : 0;
}
```

## Feature table

Source: cppreference compiler-support tables for C++20 and C++23, fetched 2026-10-19. The fetch flattened the text, so a few cells are ambiguous and are marked. Re-check the live table before quoting a single version number elsewhere. Columns give the first release with full support. MSVC numbers are `_MSC_VER` values (19.2x is VS2019, 19.3x is VS2022, 19.5x is VS2026). The last column answers whether the feature works under `-std=c++20`.

| Feature | Std | GCC / libstdc++ | Clang / libc++ | MSVC | Usable under C++20? |
| --- | --- | --- | --- | --- | --- |
| structured bindings | 17 | 7 | 4 | 19.11 | yes (not re-verified) |
| `std::span` | 20 | 10 | 7 | 19.26 | yes (measured, 3 compilers) |
| concepts (core) | 20 | 10 | 10 | 19.30 (19.23 partial) | yes (measured) |
| standard concepts library | 20 | 10 | 13 | 19.23 | yes |
| ranges | 20 | 10 | 15 (13 partial) | 19.29 | yes, but libc++ before 15 lacks it |
| `<=>`, defaulted comparisons | 20 | 10 | 10 | 19.20 | yes (measured) |
| designated initializers | 20 | 8 | 10 | 19.21 | yes. C++ requires declaration order and rejects array and nested-dotted designators |
| `consteval` | 20 | 11 (10 partial) | 17 (earlier partial) | 19.29 | yes with GCC 11 or Clang 17 or later; Clang 15 and 16 had bugs |
| `constinit` | 20 | 10 | 10 | 19.29 | yes |
| `[[likely]]`, `[[unlikely]]` | 20 | 9 | 12 | 19.26 | yes |
| coroutines (language) | 20 | 10 | 17 full (8 partial) | 19.28 | yes. GCC 10 needed `-fcoroutines`; whether GCC 11 and later turn it on by default is **UNVERIFIED**. No standard task type before C++26 `std::execution`; `std::generator` is C++23 |
| `std::source_location` | 20 | 11 | 16 (15 partial) | 19.29 | yes |
| `std::jthread`, `stop_token` | 20 | 10 | libc++ 20 (17 partial, under `-fexperimental-library`) | 19.28 | GCC and MSVC yes. Apple Clang shows a dash in cppreference. libc++ before 20: no |
| `std::format` | 20 | 13 | 17 (14 partial) | 19.29 | GCC 13, Clang with libc++ 17, or Apple Clang 15. Measured: `__cpp_lib_format` is defined at C++20 on libstdc++ 16 |
| `std::bit_cast` | 20 | 11 | 14 | 19.27 | yes |
| `std::bit_ceil` and relatives | 20 | 9 to 10 | 9 to 12 | 19.25 to 19.28 | yes |
| `std::to_array`, `std::ssize` | 20 | 10 | 10, 9 | 19.25 | yes |
| modules (language) | 20 | 11 partial (experimental, needs `-fmodules`) | 8 partial | 19.28 | no for production |
| `std::stacktrace` | 23 | 12 partial; needs a link flag | cppreference says 14 (**UNVERIFIED**, doubtful) | 19.34 | no. Needs `-lstdc++exp` on GCC 14 and later (measured: link error without it) |
| `std::print`, `<print>` | 23 | 14 | 18 (17 partial) | 19.37 | no. Measured: `__cpp_lib_print` absent at C++20, present at C++23 on libstdc++ 16; g++ 13.3 has no `<print>` |
| `std::expected` | 23 | 12 | 16 | 19.33 | no. Measured: absent at C++20, present at C++23 |
| `optional` monadic operations | 23 | 12 | 14 | 19.32 | no |
| `std::unreachable` | 23 | 12 | 15 | 19.32 | no |
| `std::to_underlying` | 23 | 11 | 13 | 19.30 | no |
| `std::byteswap` | 23 | 12 | 14 | 19.31 | no |
| `std::move_only_function` | 23 | 12 | not in libc++ | 19.32 | no |
| deducing `this` | 23 | 14 | 18 | 19.32 partial, 19.43 | no. Apple Clang: **UNVERIFIED** |
| `if consteval` | 23 | 12 | 14 | 19.44 | no. Late in MSVC |
| `auto(x)` | 23 | 12 | 15 | 19.50 | no |
| multidimensional `operator[]` | 23 | 12 | 15 | 19.42 | no |
| `std::mdspan` | 23 | 16 (measured absent on g++ 15) | 18 (17 partial) | 19.39 | no; GCC 16 only |
| `std::flat_map`, `flat_set` | 23 | 15 | 20, 21 | 19.51 | no. Measured: g++ 15 reports 202207L, g++ 16 reports 202511L |
| `std::generator` | 23 | 14 | not in libc++ | 19.43 | no |
| ranges `to`, `zip`, `enumerate`, `chunk`, `fold_*` | 23 | 13 to 15 | `to` 17; `zip` 15 partial, 22; `enumerate` 23 | 19.34 to 19.37 | no. libc++ is much later than libstdc++ |
| `std::start_lifetime_as` | 23 | 16 | no | 19.51 | no. Measured present only on libstdc++ 16 |
| `<stdfloat>` | 23 | 13 | no | 19.37 | no. Measured absent on Clang 22 |
| `import std;` | 23 | 15 (`--compile-std-module` in 16) | libc++ 17 partial, 18 | 19.35 partial, 19.36 | no for stable builds; see below |
| `[[assume]]` | 23 | 13 | 19 | 19.51 | no |
| `static operator()`, `static operator[]` | 23 | 13 | 16 | 19.44 | no |
| `#embed` | 26 | 15 | 19 (measured OK on 22) | none listed | experiments only |
| pack indexing | 26 | 15 | 19 | none listed | measured on g++ 15 and clang++ 22; experiments only |
| `= delete("reason")` | 26 | 15 | 19 | none listed | experiments only |
| contracts, reflection | 26 | 16 | none in 22.1.8 | none | do not use |
| `[[indeterminate]]`, erroneous behavior | 26 | 16 | Clang 22 warns "unknown attribute" (measured) | none | do not use the attribute |

Models often assume these, and each is wrong.

1. `std::print` exists at `-std=c++20`. It is C++23 and needs libstdc++ 14 or libc++ 18.
2. `std::expected`, `std::generator` and `std::flat_map` exist because "C++23 is out". Each has its own library floor (GCC 12, 14 and 15).
3. `std::move_only_function`, `std::generator`, `std::start_lifetime_as` and `<stdfloat>` work on Clang. With libc++ they do not. The research measured Clang 22 with libstdc++ 16, where they work, except `<stdfloat>`.
4. `std::jthread` works on macOS. Apple Clang lacks it, and libc++ before 20 needs `-fexperimental-library`.
5. `import std;` is production-ready because CMake documents it. It is experimental.
6. `std::stacktrace` links with no extra flag. It needs `-lstdc++exp` on GCC 14 and later.
7. Designated initializers work as they do in C99. C++ requires declaration order.
8. `std::format` exists in libstdc++ 12 or libc++ 16. It needs libstdc++ 13 or libc++ 17.
9. GCC 16 and Clang 22 behave alike under `-std=c++2c`. Reflection and contracts compile on GCC 16 only.
10. `consteval` and `constinit` are one feature level. `constinit` is GCC 10 and Clang 10; `consteval` is solid from GCC 11 and Clang 17.

## Do not use yet

| Item | Why |
| --- | --- |
| Reflection (`^^`, `<meta>`), contracts | GCC 16 only. Absent from Clang 22.1.8 (measured) and MSVC. Clang 23: **UNVERIFIED** |
| `std::execution`, `std::simd`, `<hive>`, `<rcu>`, `<hazard_pointer>`, `<linalg>` | No shipped library implementation found. Measured: none of the `__cpp_lib_` macros for these exist on libstdc++ 16. `std::simd` is experimental only |
| `std::inplace_vector`, `std::function_ref`, `std::copyable_function`, `std::polymorphic`, `std::indirect` | libstdc++ 16 under `-std=c++2c` only (measured). Use `boost::static_vector`, `tl::function_ref` or a plain alternative |
| `import std;` and named modules in anything that needs a stable build | Works, but CMake gates it as experimental. See below |
| `std::generator`, `std::move_only_function` in code that must build with libc++ | Not in libc++ per cppreference |
| `<stdfloat>` | GCC only |
| `<stacktrace>` | Needs `-lstdc++exp`. libc++ support is **UNVERIFIED** |
| Anything from C++29 | Not specified yet |

Use headers. Offer `import std;` only for a new, Ninja-only, single-toolchain project that accepts experimental CMake.

`import std;` in the local CMake 4.4.3 fails at configure with "Experimental `import std` support not enabled" until `CMAKE_EXPERIMENTAL_CXX_IMPORT_STD` is set to a UUID before `project()`. The UUID changes between CMake releases. With the gate set, Ninja 1.13.2 and `CMAKE_CXX_STANDARD 23`, a `std::println` program built and printed `hello 3` on g++ 16.2.1 and clang++ 22.1.8 (both with libstdc++ 16). Whether CMake 4.5 removes the gate is **UNVERIFIED**.

CMake's documentation limits `import std` to Ninja generators, Clang 18.1.2 or later, MSVC toolset 14.36 or later and GCC 15 or later. It also says exporting or installing module files is unsupported.

## Deprecations and removals to avoid

g++ 16.2.1 with `-Wall -Wextra -fsyntax-only` accepts every removed library item below and prints only a warning (measured). A build without `-Werror` is green. Check these by reading, and by building with `-Werror` at the declared standard.

| Construct | Status | Evidence | Replace with |
| --- | --- | --- | --- |
| `std::auto_ptr` | deprecated C++11, removed C++17 | g++ 16 at C++17, 20 and 23: only a `-Wdeprecated-declarations` warning. libc++ removes it by default | `std::unique_ptr` |
| `std::random_shuffle` | removed C++17 | warning only in libstdc++ 16 (measured) | `std::shuffle` with an engine |
| `register` | removed as a storage class in C++17 | g++ 16 warns `[-Wregister]`; Clang makes it an error with `-pedantic-errors` (not run) | delete the keyword |
| `std::bind1st`, `bind2nd`, `ptr_fun`, `mem_fun` | removed C++17 | warning only in libstdc++ 16 (measured) | lambdas, `std::bind_front`, `std::mem_fn` |
| `std::result_of` | deprecated C++17, removed C++20 | compiled with no warning on g++ 16 (measured); the removal itself is **UNVERIFIED** in the text fetched | `std::invoke_result_t` |
| `<codecvt>`, `std::wstring_convert` | deprecated C++17; removal adopted for C++26 | g++ 16 at C++17 and C++26: only a deprecation warning on `wstring_convert` | ICU or a small UTF-8 library |
| `volatile` compound assignment and `++` | deprecated C++20, some uses un-deprecated in C++23 | g++ 16 gave no warning at C++20 in the test; the deprecation is from cppreference | `std::atomic`, or `v = v + 1` for hardware registers |
| implicit `this` capture by `[=]` | deprecated C++20 | measured: `warning: implicit capture of 'this' via '[=]' is deprecated in C++20 [-Wdeprecated]` | `[=, this]` or `[*this]` |
| `u8"..."` literal type | C++20 made it `const char8_t[]` | measured: `const char* c = u8"hi";` is an error at C++20 and fine at C++17 | `const char8_t*`, `std::u8string`, or drop the prefix |
| `allocator::is_always_equal`, strstreams, `shared_ptr` atomic free functions, no-argument `string::reserve()` | removed or deprecated in C++26 | cppreference C++26 table | `std::atomic<std::shared_ptr<T>>`, `reserve(n)` |
| `std::aligned_storage`, `aligned_union` | deprecated C++23 | cppreference | `alignas` with `std::byte[N]` |
| arithmetic on enums, array comparisons | deprecated C++20, removed C++26 | cppreference | explicit casts |
| comma in subscripts `a[i, j]` | deprecated C++20, redefined in C++23 | cppreference | `a[i, j]` only with a C++23 `operator[]` |
| `std::is_trivial` | deprecated C++26 | cppreference | `is_trivially_copyable` plus `is_trivially_default_constructible` |
| `memory_order::consume` | defanged in C++26 | cppreference | `memory_order::acquire` |
| `throw()`, dynamic exception specifications | removed C++20 and C++17 | **UNVERIFIED** (not re-fetched) | `noexcept` |
| `std::uncaught_exception` | removed C++20 | **UNVERIFIED** (not re-fetched) | `std::uncaught_exceptions()` |

The first block below fails the strict gate only because the gate turns warnings into errors. The second is the measured C++20 `u8` change.

```cpp
// bad-gate gate=compiler std=17 slug=auto_ptr_removed
#include <memory>

namespace {

auto make() -> std::auto_ptr<int> {
    return std::auto_ptr<int>{new int{1}};
}

} // namespace

auto main() -> int {
    return make().get() != nullptr ? 0 : 1;
}
```

```cpp
// bad-gate gate=compiler slug=u8_literal_at_20
namespace {

auto greeting() -> const char* {
    return u8"hi";
}

} // namespace

auto main() -> int {
    return greeting() != nullptr ? 0 : 1;
}
```

```cpp
// bad-gate gate=compiler slug=implicit_this_capture
namespace {

class Counter {
public:
    auto reader() const {
        return [=] { return count_; };
    }

private:
    int count_ = 0;
};

} // namespace

auto main() -> int {
    return Counter{}.reader()();
}
```

```cpp
// good slug=explicit_this_capture
namespace {

class Counter {
public:
    auto reader() const {
        return [*this] { return count_; };
    }

private:
    int count_ = 0;
};

} // namespace

auto main() -> int {
    return Counter{}.reader()();
}
```

## Declaring and checking the standard

Declare the standard in CMake, the default build system:

```cmake
cmake_minimum_required(VERSION 3.25)
project(widget LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)            # default for targets in this directory
set(CMAKE_CXX_STANDARD_REQUIRED ON)   # fail instead of decaying to an older standard
set(CMAKE_CXX_EXTENSIONS OFF)         # -std=c++20, not -std=gnu++20
add_library(widget src/widget.cpp)
target_compile_features(widget PUBLIC cxx_std_20)   # the minimum consumers inherit
```

For a library, prefer `target_compile_features(<t> PUBLIC cxx_std_NN)`. It is a minimum, it propagates to consumers, and it does not downgrade a consumer that already asks for C++23. Measured with CMake 4.4.3 and Ninja: `cxx_std_26` configured and emitted `-std=c++26` on g++ 16, g++ 15 and clang++ 22. Without `CMAKE_CXX_EXTENSIONS OFF`, CMake emits `-std=gnu++NN`.

For an existing project, look for the declared standard in this order: `CMakeLists.txt`, `CMakePresets.json`, `compile_commands.json`, `meson.build` (`cpp_std`), `.bazelrc`, `Makefile`, then `.clang-tidy` and CI.

## The oldest-compiler check

C++ has no `rust-version` key and no `cargo +<toolchain> check`. The floor is two facts: a standard and a minimum compiler and library version. Writing them down checks neither, so make the check explicit.

1. Record the floor in one place and make configuration fail below it. This is plain CMake and was not run in the research.

```cmake
if(CMAKE_CXX_COMPILER_ID STREQUAL "GNU" AND CMAKE_CXX_COMPILER_VERSION VERSION_LESS 13)
  message(FATAL_ERROR "widget needs GCC >= 13")
elseif(CMAKE_CXX_COMPILER_ID STREQUAL "Clang" AND CMAKE_CXX_COMPILER_VERSION VERSION_LESS 17)
  message(FATAL_ERROR "widget needs Clang >= 17")
endif()
```

2. Gate step, the C++ analogue of the Rust MSRV build. When the project declares a minimum compiler, build the library and binary targets, not tests or examples, with that compiler and the declared `-std=`. Old compilers are rarely installed, so use a container. The container's build user needs read access to the source.

```bash
docker run --rm -v "$PWD":/src:ro -v "$PWD/.build-min":/build -w /src <image-with-oldest-compiler> \
  sh -c 'cmake -S . -B /build -G Ninja -DCMAKE_CXX_COMPILER=g++ -DCMAKE_BUILD_TYPE=Release \
         -DBUILD_TESTING=OFF && cmake --build /build --target <lib-and-bin-targets>'
```

3. Skip step 2 when the project declares no minimum. A missing toolchain is reported, not a gate failure.

## The declared-standard check

Run this first, because it needs no container. Compile the touched files with the declared standard, not the local default:

```bash
g++ -std=c++20 -fsyntax-only -Wall -Wextra -Werror src/file.cpp
```

If the project declares C++17, use `-std=c++17`. This catches C++20 syntax and library use. The measured library-floor check: a file with `#if !defined(__cpp_lib_expected)` followed by `#error` fails at `-std=c++20` and passes at `-std=c++23` on g++ 16.2.1 and clang++ 22.1.8.

## Language-mode pitfalls

| Pitfall | Facts |
| --- | --- |
| `gnu++20` against `c++20` | `-std=c++20` defines `__STRICT_ANSI__` and drops GNU keywords. Measured: `typeof(a) b` compiles under `gnu++20` and fails under `c++20` on g++ 16 and clang++ 22. Variable-length arrays are not distinguished; both modes accept them unless `-Wvla` or `-pedantic-errors` is set. CMake's default, with `CXX_EXTENSIONS` unset, is `gnu++NN`. Set `CMAKE_CXX_EXTENSIONS OFF` |
| `_GLIBCXX_USE_CXX11_ABI` | Measured on g++ 16: the default is `1` and `sizeof(std::string)` is 32; with `-D_GLIBCXX_USE_CXX11_ABI=0` it is 8 (the old copy-on-write string). Every object and library linked together must agree, or the link fails on `std::__cxx11::basic_string`. Set it only to match a prebuilt library. libstdc++ only |
| libstdc++ ABI changes in GCC 16 | `std::variant` layout in C++17 mode changed (restore with `_GLIBCXX_USE_VARIANT_CXX17_OLD_ABI`); `generate_canonical` changed (`_GLIBCXX_USE_OLD_GENERATE_CANONICAL`); several C++20 components changed against earlier releases |
| libstdc++ against libc++ | Do not mix them in one process or across a C++ API boundary. Clang defaults to libstdc++ on Linux (measured: Clang 22 here used libstdc++ 16 headers) and libc++ on macOS. Pass the same `-stdlib` to the whole build, dependencies included. `-stdlib=libc++` needs libc++ installed, which it is not here |
| `-fno-exceptions`, `-fno-rtti` | Measured on g++ 16 and clang++ 22 at C++20: `try` and `throw` are hard errors, and `dynamic_cast` is an error with `-fno-rtti`. The standard library still compiles. With `-fno-exceptions`, libstdc++ `vector::at(5)` prints `vector::_M_range_check` and aborts the process (exit 134). It does not return an error. Check the build flags before writing `throw`, relying on `valueless_by_exception`, `std::function` (throws `bad_function_call`) or `std::any` |
| Game and embedded builds | Often C++17 or C++20 only, with custom allocators, no RTTI, no exceptions and a vendor compiler older than mainline. General knowledge, not measured. `<format>` and `<print>` pull in a lot of code; check the size |

```cpp
// bad-gate gate=compiler slug=gnu_typeof
namespace {

auto twice(int value) -> int {
    typeof(value) copy = value;
    return value + copy;
}

} // namespace

auto main() -> int {
    return twice(0);
}
```

The next block is never run. It shows the `-fno-exceptions` abort the research measured.

```cpp
// illustrative
#include <vector>

// Built with -fno-exceptions on g++ 16.2.1, at(5) aborts with exit 134.
auto read(const std::vector<int>& values) -> int {
    return values.at(5);
}
```

## When the project's rules differ

The declared standard and the declared compilers always win over the defaults here. If a project builds with C++17 or C++14, use only what that standard and the project's minimum compiler provide, and report a useful newer feature in prose instead of raising the standard. If the project sets `-fno-exceptions` or `-fno-rtti`, follow its error style and do not write `throw`. Existing uses of removed constructs, `gnu++` modes or a non-default `_GLIBCXX_USE_CXX11_ABI` are reported, never rewritten, unless the task is that change. A project's own `.clang-tidy` and `.clang-format` replace the shipped ones. Never edit a project configuration so that a check passes.
