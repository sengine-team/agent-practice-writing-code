# C++ public API, headers and ABI

An ABI break in C++ prints wrong results and no error. The research built a shared library in two versions and an app compiled against the first. Version 2 added a virtual function in the middle of `Shape` and swapped the member order of `Point`. Running the app unchanged against version 2 (g++ 16.2.1, `-std=c++20`) gave:

```text
against v1:             area=10 perimeter=20 sum=102
against v2, no rebuild: area=4  perimeter=10 sum=201
```

No crash, no warning, no linker message. `area()` called the new `sides()` slot because the virtual table shifted, and `Point{x=1, y=2}` was read with the swapped layout. The dynamic linker checks only the SONAME and symbol names, never layouts. A compiler cannot catch this, so this document gives rules a reviewer applies, then the checks that do exist.

The two blocks below reconstruct the change from the research description. The original source files were not kept, and the demonstration needs two libraries, so both blocks are illustrative.

```cpp
// illustrative slug=abi_v1
struct Point {
    int x;
    int y;
};

class Shape {
public:
    virtual ~Shape();
    virtual int area() const = 0;
    virtual int perimeter() const = 0;
};
```

```cpp
// illustrative slug=abi_v2
struct Point {
    int y;
    int x;
};

class Shape {
public:
    virtual ~Shape();
    virtual int sides() const = 0;
    virtual int area() const = 0;
    virtual int perimeter() const = 0;
};
```

## What breaks the ABI

These changes to a public header break the ABI. The first two bullets ran silently in the research: a virtual function added in the middle, and swapped member order.

- Adding, removing or reordering virtual functions.
- Adding, removing, reordering or retyping data members, or adding a base class.
- Changing an enum's underlying type or size.
- Changing a function signature, `const` or `noexcept`. Most of these change the mangled name, so they fail at link time instead of silently.
- Changing the body of an inline function. Old callers keep the old body, which splits the one-definition rule silently.
- Changing default arguments, which are baked into callers, or changing a template's layout.
- Changing an `inline namespace`, or changing a struct from trivially copyable to not.

Adding a non-virtual member function, a new free function or a new class is compatible. Two ways to extend safely are to add a new virtual function at the end of the class, or to add a new interface class.

The standard library is part of your ABI. `_GLIBCXX_USE_CXX11_ABI` (default 1 in modern GCC) puts an `[abi:cxx11]` tag in mangled names. Measured: building one object with `-D_GLIBCXX_USE_CXX11_ABI=0` against an object built with the default fails with `undefined reference to name[abi:cxx11]()`.

So `std::string` in the public API of a prebuilt shared library ties every consumer to the same standard library, the same ABI macro and the same compiler major version. For a library shipped as source or as a static library, standard types are fine. For a prebuilt shared library used by unknown compilers, expose a C boundary, described at the end.

## Checking an ABI

Use `abidiff` from libabigail when it is installed:

```bash
abidiff --headers-dir1 old/include --headers-dir2 new/include old.so new.so
```

The exit code is a bitmask: 4 means an ABI change and 8 means an incompatible change. It needs `-g` debug information for type layout. It was not installed on the research machine, so its behavior here is **UNVERIFIED**. If `abidiff` is absent, say so and review the list above by hand. Never claim ABI compatibility without a tool or a review. `abi-compliance-checker` is an older tool whose maintenance status is **UNVERIFIED**.

Two cheap checks need no extra tool, and the research ran both: diff `nm -D --defined-only lib.so | c++filt` against the previous release, and read the SONAME with `readelf -d lib.so | grep SONAME`.

## Headers

Every header must compile alone and include what it uses. The failure is masked when a `.cpp` includes `<string>` before the header, and it appears later when include order changes. The research gate is a one-line translation unit that includes only the public header, built as an OBJECT library in the test directory (see the build document). CMake's `VERIFY_INTERFACE_HEADER_SETS` generates the same check, but the research did not run it, so it is **UNVERIFIED**.

`misc-include-cleaner` is the include-what-you-use check that needs no extra install. It reports both directions: `included header vector is not used directly` and `no header providing "std::string" is directly included`. It is on in the shipped tidy configuration. If a project has an umbrella or generated export header, configure its `IgnoreHeaders` option. The first block below includes a header it never uses. The second uses `std::string_view` and gets it only through `<string>`.

```cpp
// bad-gate gate=tidy slug=unused_include
#include <string>
#include <vector>

namespace {

auto shout(const std::string& text) -> std::string {
    return text + "!";
}

} // namespace

auto main() -> int {
    return shout("hi").empty() ? 1 : 0;
}
```

```cpp
// bad-gate gate=tidy slug=indirect_include
#include <string>

namespace {

auto length(std::string_view text) -> std::size_t {
    return text.size();
}

} // namespace

auto main() -> int {
    return length("hi") == 2 ? 0 : 1;
}
```

A correct header includes what it uses and defines constants as `inline constexpr`. Start the real file with `#pragma once` or an include guard, one style per repository. `llvm-header-guard` only enforces the guard name style, and the research did not test how it handles `#pragma once` repositories, which is **UNVERIFIED**.

The block below is small on purpose. The harness compiles every block as a source file, and `misc-use-internal-linkage` flags any ordinary function or class defined there. For the same reason, the class examples further down sit in anonymous namespaces, which a real header must not do. The block omits the guard because the strict warnings reject `#pragma once` in a source file.

```cpp
// good slug=self_contained_header
#include <cstddef>
#include <string_view>

inline constexpr std::size_t kMaxName = 64;
inline constexpr std::string_view kDefaultName = "world";

auto main() -> int {
    return kDefaultName.size() <= kMaxName ? 0 : 1;
}
```

### One definition per program

A definition in a header needs `inline`, or `constexpr` for constants. A plain `int counter = 0;` in a header is defined in every translation unit that includes it. The research measured the failure: the linker reports `multiple definition of 'counter'` once two translation units include the header. With one includer it links silently.

The worse case is two different bodies for the same inline function in two translation units. It links silently with no diagnostic. The research did not run it, so treat it as the standard's rule and **UNVERIFIED** locally.

The correct forms are `inline int counter = 0;` or `inline constexpr int kLimit = 8;`. A namespace-scope `constexpr` has internal linkage unless it is also `inline`, so use `inline constexpr` for a constant that needs one address.

```cpp
// illustrative slug=odr_counter
// odr.hpp, included by a.cpp and b.cpp
int counter = 0; // link error: multiple definition of `counter'
```

Use an anonymous namespace for internal linkage in a `.cpp` file, never in a header. Each translation unit would get its own copy, and an inline function that uses it can break the one-definition rule. Forward-declare in a header where a pointer or reference is enough, and include in the `.cpp`. The header must still include what it uses by value.

`inline namespace v1 { }` changes mangled names (`lib::v1::f`), though `lib::f()` still resolves. It is a deliberate ABI-break tool: put a new version in a new inline namespace and keep the old one non-inline. Do not use it for grouping.

## Type and signature design

Most of these rules have a compiler warning or a clang-tidy check. The table lists what the research verified with g++ 16.2.1 and clang++ 22.1.8 at `-std=c++20`.

| Defect | g++ flag | clang++ flag | clang-tidy check |
| --- | --- | --- | --- |
| overriding without `override` | `-Wsuggest-override` | `-Wsuggest-override`, `-Winconsistent-missing-override` | `modernize-use-override` |
| virtual functions with a public non-virtual destructor | `-Wnon-virtual-dtor` | `-Wnon-virtual-dtor` | `cppcoreguidelines-virtual-class-destructor` |
| `delete` through a base with no virtual destructor | `-Wdelete-non-virtual-dtor` | `-Wdelete-non-abstract-non-virtual-dtor` | |
| implicit single-argument constructor | none | none | `google-explicit-constructor` |
| user destructor without copy and move | `-Wdeprecated-copy-dtor` (partial) | same | `cppcoreguidelines-special-member-functions` |
| public data members | | | `misc-non-private-member-variables-in-classes` |
| discarded `[[nodiscard]]` result | `-Wunused-result` | `-Wunused-result` | |
| call to a `[[deprecated]]` function | `-Wdeprecated-declarations` | same | |

Both warnings in the last two rows are on by default and become errors under `-Werror`. The shipped strict configuration sets `WarningsAsErrors: '*'`, so every check below fails the gate.

### Overrides and virtual destructors

```cpp
// bad-gate gate=compiler slug=missing_override
namespace {

struct Base {
    Base() = default;
    Base(const Base&) = delete;
    auto operator=(const Base&) -> Base& = delete;
    virtual ~Base() = default;
    virtual void run();
};

struct Derived : Base {
    void run();
};

} // namespace

auto main() -> int {
    Derived derived;
    derived.run();
    return 0;
}
```

The correct form is an abstract interface that cannot be copied (Core Guidelines C.67 asks polymorphic classes to suppress copying so they cannot be sliced) with a virtual destructor, and leaf classes marked `final` and `override`. Do not mark a class `final` if it is an extension point.

```cpp
// good slug=interface_class
namespace {

class Shape {
public:
    Shape() = default;
    Shape(const Shape&) = delete;
    auto operator=(const Shape&) -> Shape& = delete;
    Shape(Shape&&) = delete;
    auto operator=(Shape&&) -> Shape& = delete;
    virtual ~Shape() = default;
    [[nodiscard]] virtual auto area() const -> int = 0;
};

class Square final : public Shape {
public:
    explicit Square(int side) : side_(side) {}
    [[nodiscard]] auto area() const -> int override { return side_ * side_; }

private:
    int side_;
};

} // namespace

auto main() -> int {
    const Square square{3};
    const Shape& shape = square;
    return shape.area() == 9 ? 0 : 1;
}
```

### Explicit constructors

A single-argument constructor without `explicit` is an implicit conversion. No compiler flag catches it. `google-explicit-constructor` does.

```cpp
// bad-gate gate=tidy slug=implicit_constructor
namespace {

struct Id {
    Id(int value) : value_(value) {}
    int value_;
};

} // namespace

auto main() -> int {
    const Id id = 3;
    return id.value_ == 3 ? 0 : 1;
}
```

### The rule of five

A class with a user-provided destructor needs its copy and move operations declared. `cppcoreguidelines-special-member-functions` catches the omission. Prefer the rule of zero, where no special member is declared. Otherwise declare all five with `= default` or `= delete`. The shipped configuration permits a sole defaulted destructor.

```cpp
// bad-gate gate=tidy slug=missing_special_members
namespace {

class Guard {
public:
    Guard() = default;
    ~Guard() { release(); }

private:
    void release() noexcept {}
};

} // namespace

auto main() -> int {
    const Guard guard;
    return 0;
}
```

```cpp
// good slug=rule_of_five
namespace {

class Guard {
public:
    Guard() = default;
    Guard(const Guard&) = delete;
    auto operator=(const Guard&) -> Guard& = delete;
    Guard(Guard&&) noexcept = default;
    auto operator=(Guard&&) noexcept -> Guard& = default;
    ~Guard() { release(); }

private:
    void release() noexcept {}
};

} // namespace

auto main() -> int {
    const Guard guard;
    return 0;
}
```

### Default arguments on virtual functions

Default arguments are bound statically. The research measured a program that compiled clean under `-Wall -Wextra` and called the base default through a base reference: it printed `1`, not the derived class's `2`. Neither compiler warned. The shipped tidy configuration enables `google-default-arguments`, which flags the declaration. Use overloads or a non-virtual wrapper (Core Guidelines C.140).

```cpp
// bad-gate gate=tidy slug=virtual_default_argument
namespace {

struct Base {
    Base() = default;
    Base(const Base&) = delete;
    auto operator=(const Base&) -> Base& = delete;
    virtual ~Base() = default;
    [[nodiscard]] virtual auto value(int x = 1) const -> int { return x; }
};

} // namespace

auto main() -> int {
    const Base base;
    return base.value() == 1 ? 0 : 1;
}
```

### Discarded results and deprecation

Put `[[nodiscard]]` on pure queries, factories and error-returning functions, or on an error type itself with `class [[nodiscard]] Error`. The research found `modernize-use-nodiscard` noisy, because it flags every const getter, and the shipped configuration turns it off. Apply the attribute by rule and review instead.

`[[deprecated("use greet()")]]` keeps the symbol for ABI compatibility and warns callers. Never delete it before the next major version. In the research fixture, calling the deprecated `hello` and discarding the result of `greet` under `-Wall -Werror` gave `error: ... is deprecated: use greet() [-Werror=deprecated-declarations]` and `error: ignoring return value of ... declared with attribute 'nodiscard' [-Werror=unused-result]`.

```cpp
// bad-gate gate=compiler slug=discarded_result
namespace {

[[nodiscard]] auto greet() -> int {
    return 1;
}

[[deprecated("use greet()")]] auto hello() -> int {
    return 2;
}

} // namespace

auto main() -> int {
    greet();
    return hello();
}
```

### noexcept, enums and parameters

Put `noexcept` on move operations, `swap`, destructors (implicitly) and functions that truly cannot throw. Do not promise it on functions that allocate. Since C++17 it is part of the function type, so changing it can break pointers to functions.

In a public API use `enum class` with an explicit underlying type. The research measured `sizeof` of a plain `enum` as 4, of `enum class Level : unsigned char` as 1, and of an enum with a value above 32 bits as 8. Changing the type later is an ABI break.

Take read-only input as `std::string_view` or `std::span<const T>`, cheap types by value, expensive ones by `const&`, and sinks by value then move. Do not return a `string_view` or `span` into a temporary. Do not store a `string_view` parameter unless the contract says the caller keeps the data alive. Return values by value, return references only to members that outlive the call, never return `T&&`, and pass ownership with `std::unique_ptr`.

```cpp
// good slug=enum_class_underlying
#include <cstdint>

namespace {

enum class Level : std::uint8_t { low, high };

static_assert(sizeof(Level) == 1);

} // namespace

auto main() -> int {
    return Level::high == Level::low ? 1 : 0;
}
```

### Pimpl

A pimpl class keeps private members out of the header, so they can change without an ABI break. The destructor and the move operations must be defined where `Impl` is complete. A model forgets the out-of-line `~X();` every time. The first block defaults the destructor inline, where `Impl` is incomplete, and fails to compile. The second shows the header part and the source part together.

```cpp
// bad-gate gate=compiler slug=pimpl_inline_destructor
#include <memory>

class Widget {
public:
    Widget() = default;
    ~Widget() = default;

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

auto main() -> int {
    Widget widget;
    return 0;
}
```

```cpp
// good slug=pimpl_out_of_line
#include <memory>
#include <utility>

namespace {

// Header part.
class Widget {
public:
    Widget();
    Widget(const Widget&) = delete;
    auto operator=(const Widget&) -> Widget& = delete;
    Widget(Widget&&) noexcept;
    auto operator=(Widget&&) noexcept -> Widget&;
    ~Widget();

    [[nodiscard]] auto size() const noexcept -> int;

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

// Source part, where Impl is complete.
struct Widget::Impl {
    int size = 3;
};

Widget::Widget() : impl_(std::make_unique<Impl>()) {}
Widget::Widget(Widget&&) noexcept = default;
auto Widget::operator=(Widget&&) noexcept -> Widget& = default;
Widget::~Widget() = default;

auto Widget::size() const noexcept -> int {
    return impl_->size;
}

} // namespace

auto main() -> int {
    Widget first;
    Widget second{std::move(first)};
    second = Widget{};
    return second.size() == 3 ? 0 : 1;
}
```

### Other design rules

These have no gate, so apply them in review.

- Keep operators as non-members in the type's namespace. A friend defined in the class is found only through argument-dependent lookup, which is the right form for an operator. Do not declare a template named `swap`, `begin` or `size` in a namespace shared with user types.
- Use templates in headers only when the type set is open. For a bounded set, write `extern template class Foo<int>;` in the header and `template class Foo<int>;` in one `.cpp`. Constrain templates with `requires` or concepts so errors name the concept, not an instantiation backtrace.
- Wrap ids and units in a struct with an `explicit` constructor instead of passing `int, int`. `bugprone-easily-swappable-parameters` exists, but the shipped configuration turns it off because it fires on any pair of same-type parameters, and its output was not exercised in the research.
- Follow the repository's naming. With no convention, `snake_case` matches the standard library and `CamelCase` matches Qt, Google and LLVM style. Do not mix them.
- Cite the C++ Core Guidelines by rule name and link the page. The research recalled the rule numbers (I.11, C.35, C.67, C.140, SF.11 and others) from memory and did not re-fetch them, so the numbers are **UNVERIFIED**.

## Visibility, SOVERSION and the C boundary

Hide symbols by default and export deliberately. Set `CXX_VISIBILITY_PRESET hidden` and `VISIBILITY_INLINES_HIDDEN ON`, then mark the public API with the macros from `generate_export_header`. In the research fixture, `nm -D --defined-only` listed exactly the two `GREETER_EXPORT` functions. On Windows the same macro expands to `__declspec(dllexport)` or `dllimport`, and a static build needs `GREETER_STATIC_DEFINE` defined PUBLIC. `CMAKE_WINDOWS_EXPORT_ALL_SYMBOLS` is Windows-only and cannot export data, so avoid it. This is the fixture's public header:

```text
#pragma once
#include <string>
#include <string_view>
#include <greeter/export.h>

namespace greeter {

/// Builds a greeting for `name`. Allocates.
[[nodiscard]] GREETER_EXPORT std::string greet(std::string_view name);

/// Deprecated since 1.2.0; use greet().
[[deprecated("use greet()")]] GREETER_EXPORT std::string hello(std::string_view name);

}  // namespace greeter
```

Set `SOVERSION` to the major version, and bump it on an ABI break, not on a release number alone. It is independent of semver for the source API, because an ABI break can ship in a minor release that stays source-compatible. The fixture's `VERSION 1.2.0` and `SOVERSION 1` produced `libgreeter.so.1.2.0`, the symlinks `libgreeter.so.1` and `libgreeter.so`, and `SONAME libgreeter.so.1`. The CMake settings are in the build document.

For a plugin boundary or cross-language use, expose a C-style API with `extern "C"`: plain C types, caller-supplied buffers or an opaque handle with explicit create and destroy functions, status codes, and no exceptions across it. An exception that crosses a C frame is undefined behavior, so catch everything inside. Guard the header with `#ifdef __cplusplus` when C code includes it. This is Core Guidelines I.26, the cross-compiler ABI advice.

```cpp
// good slug=c_boundary
#include <cstddef>
#include <exception>
#include <string>

namespace {

auto render(int value) -> std::string {
    return std::to_string(value);
}

} // namespace

extern "C" {

// Writes the decimal text of value into out, which holds capacity bytes.
// Returns 0 on success and -1 on any failure. Never throws.
int widget_format(int value, char* out, std::size_t capacity) noexcept;

int widget_format(int value, char* out, std::size_t capacity) noexcept {
    try {
        const std::string text = render(value);
        if (out == nullptr || text.size() + 1 > capacity) {
            return -1;
        }
        text.copy(out, text.size());
        out[text.size()] = '\0';
        return 0;
    } catch (const std::exception&) {
        return -1;
    }
}

} // extern "C"

auto main() -> int {
    char buffer[8] = {};
    return widget_format(42, buffer, sizeof buffer) == 0 && buffer[0] == '4' ? 0 : 1;
}
```

## Versioning

Source compatibility is harder to promise in C++ than in Rust. Adding an overload can change overload resolution for existing calls, and adding a name to a namespace can create ambiguity with `using namespace`.

| Change | Version bump |
| --- | --- |
| Removing or renaming a public symbol, changing a signature, adding a pure virtual function to an extension-point class, changing enum constant values | major |
| A new function, class or overload (check the effect on overload resolution), or a new overload in place of a new default argument | minor |
| A behavior fix or an internal change | patch |
| Before 1.0 | bump minor for a break |

Deprecate with `[[deprecated("use X")]]` one minor version before removal. Define `<PROJECT>_VERSION_MAJOR`, `_MINOR` and `_PATCH` macros from `project(VERSION)` through `configure_file` or a generated `version.h`, and keep the mapping from semver to SOVERSION in the changelog. C++ has no common equivalent of `cargo semver-checks`; that none exists is **UNVERIFIED**. `abidiff` covers only the binary half.

## Defects no tool caught

The research found these with no gate. Review for them.

1. A silent ABI break, shown at the top of this document.
2. A default argument on a virtual function. Compilers are silent; only `google-default-arguments` flags it.
3. An inline function with different bodies in two translation units (untested; the standard's rule).
4. A wrong `PUBLIC` or `PRIVATE` choice in `target_link_libraries`, which leaks a dependency to consumers.
5. A dangling `string_view` or `span` return. `-Wdangling-gsl` on Clang and `-Wdangling-reference` on GCC 13 and later catch some; their coverage was not tested and is **UNVERIFIED**.
6. An added overload that changes existing resolution, or an argument-dependent-lookup surprise.
7. A missing `find_dependency` in the package config file, visible only downstream.
8. Include order that hides a missing include in a header, found only by the header-alone target.

## When the project's rules differ

A project's own `.clang-tidy`, `.clang-format`, naming scheme, include-guard style and exception policy replace the defaults here. The ABI rules do not change with them: they follow from what is shipped, so apply them whenever a library is prebuilt and shared. A project that ships source or a static library only may use standard types in its API and may skip SONAME work, but say so. Existing patterns, such as plain enums, implicit constructors, default arguments on virtual functions or missing `[[nodiscard]]`, are reported and not rewritten, because changing them can break the ABI or callers. Never edit a project configuration so that a check passes.
