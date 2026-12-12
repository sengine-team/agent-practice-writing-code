# C++ antipatterns the gate does not catch

Lifetime and invalidation bugs compile clean under every static tool the research ran. On 2026-10-19 a reference held across `push_back` and a `string_view` member bound to a temporary both passed g++ 16.2.1, clang++ 22.1.8 and the full clang-tidy 22.1.8 check set. Only AddressSanitizer or the libstdc++ debug mode found them. A `[this]` lambda that outlives its object also passed every static tool, but the research did not run that case under a sanitizer. This document lists the eight ownership and lifetime traps a model writes by default, the five suppression rules, and the defects that no tool measured here can see.

The measured picture comes from a 48-defect corpus. Use it to decide where to spend review attention: the gate is necessary and not sufficient, and the sanitizer tier covers the rest.

| Tier | Defects caught of 48 |
| --- | --- |
| Default build, either compiler | 10 |
| Strict compiler warnings, either compiler | 23 (g++ 22, clang++ 18) |
| clang-tidy baseline | 29 |
| Strict warnings plus tidy baseline | 40 |
| Plus `-Weverything` and `g++ -fanalyzer` | 42 |
| Plus ASan, UBSan and TSan | 47 |

Five defects only the sanitizers caught: iterator invalidation, a data race (TSan), signed overflow, a reference member bound to a temporary, and a `shared_ptr` cycle leak. One defect nothing caught: a manual `lock()` with an early return that never unlocks. Eleven defects were caught by a compiler warning and not by tidy, and 17 by tidy and not by any compiler warning, so the gate needs both.

## The eight ownership and lifetime traps

Each trap has a verdict from running the tools: ENFORCED means a gate tool flags the bad form, PARTIALLY means it flags some shapes, and NOT CAUGHT means every tool run compiled it clean. Every pair below is a marked block, so the doc-example harness checks that the good form passes the gate and that the bad form fails the layer it names. A block marked `bad-behavior` without a sanitizer is compiled and put through the whole gate and is never run. That is the proof that the gate cannot see it.

| # | Trap | Verdict | Tool and check |
| --- | --- | --- | --- |
| 1 | Owning raw `new` and `delete` | ENFORCED | `cppcoreguidelines-owning-memory`, `modernize-make-unique` |
| 2 | `shared_ptr` by reflex; smart pointers as parameters | PARTIALLY | `performance-unnecessary-value-param` flags a by-value `shared_ptr` that is only read. Nothing flags `const shared_ptr&`, `const unique_ptr&` or an unneeded `shared_ptr` member |
| 3 | Dangling views, references, pointers | PARTIALLY | A returned view of a temporary: clang only. A view stored in a member: no tool |
| 4 | Moves | ENFORCED, mostly | `bugprone-use-after-move`, `-Wpessimizing-move`, `performance-move-const-arg` |
| 5 | Special members and slicing | ENFORCED, mostly | `cppcoreguidelines-special-member-functions`, `cppcoreguidelines-slicing`. Slicing through a container is NOT CAUGHT |
| 6 | Iterator and reference invalidation | NOT CAUGHT | Runtime only: ASan, `_GLIBCXX_DEBUG` |
| 7 | `auto` that copies | PARTIALLY | `performance-for-range-copy` when the copy is only read. A mutated copy is NOT CAUGHT |
| 8 | Lambda captures that outlive their scope | PARTIALLY | `clang-analyzer-core.StackAddressEscape` for a `[&]` lambda returned from a function. Not `[this]`, not a detached thread |

The block slugs use the trap names `raw_new`, `shared_ptr`, `dangling_view`, `use_after_move`, `special_members`, `invalidation`, `auto_copy` and `lambda_capture`, each with a `_good` and a `_bad` block.

### Owning raw new and delete

Own every allocation with `std::unique_ptr` or a container. The research ran `cppcoreguidelines-owning-memory` on the raw form: it fires at the `new` that returns a resource from a function whose return type is not `gsl::owner<>`, and at the `delete`. GSL is not installed here, and without it the check still fires on every `new` and `delete`, which is the intent. `unique_ptr<int> p(new int(1))` is flagged by `modernize-make-unique`. g++ and clang++ at full warnings were silent. A project that truly needs a raw owner, such as a pool or a C API handoff, uses a narrow `NOLINT(check): reason` and an `// INVARIANT:` comment.

```cpp
// good slug=raw_new_good
#include <memory>
#include <string>

namespace {

struct Widget {
    std::string name;
};

auto make_widget() -> std::unique_ptr<Widget> {
    return std::make_unique<Widget>(Widget{"a"});
}

} // namespace

auto main() -> int {
    const auto widget = make_widget();
    return widget->name.size() == 1 ? 0 : 1;
}
```

```cpp
// bad-gate gate=tidy slug=raw_new_bad
#include <string>

namespace {

struct Widget {
    std::string name;
};

auto make_widget() -> Widget* {
    return new Widget{"a"};
}

} // namespace

auto main() -> int {
    const Widget* widget = make_widget();
    const auto length = widget->name.size();
    delete widget;
    return length == 1 ? 0 : 1;
}
```

### shared_ptr by reflex and smart pointers as parameters

Use `unique_ptr` unless ownership is truly shared. A function that only uses an object takes `T&` or `const T&`, or `T*` when null is allowed. A function that takes ownership takes `std::unique_ptr<T>` by value. `shared_ptr` appears in a signature only when the callee shares ownership (Core Guidelines R.30 to R.37 and F.7).

The tools cover one shape. `performance-unnecessary-value-param` flags a by-value `shared_ptr` that is only read, which is the first bad block. No clang-tidy 22.1.8 check flags `const shared_ptr<W>&` or `const unique_ptr<W>&` parameters that only dereference, or a `shared_ptr` member that nothing shares. The second bad block compiles clean through the whole gate, so it is a review item.

```cpp
// good slug=shared_ptr_good
#include <memory>
#include <utility>

namespace {

struct Widget {
    int value;
};

auto read(const Widget& widget) -> int {
    return widget.value;
}

auto adopt(std::unique_ptr<Widget> widget) -> int {
    return widget->value;
}

} // namespace

auto main() -> int {
    auto widget = std::make_unique<Widget>(Widget{3});
    const int seen = read(*widget);
    return adopt(std::move(widget)) == seen ? 0 : 1;
}
```

```cpp
// bad-gate gate=tidy slug=shared_ptr_bad
#include <memory>

namespace {

struct Widget {
    int value;
};

auto read(std::shared_ptr<Widget> widget) -> int {
    return widget->value;
}

} // namespace

auto main() -> int {
    return read(std::make_shared<Widget>(Widget{3})) == 3 ? 0 : 1;
}
```

```cpp
// bad-behavior slug=shared_ptr_cref
#include <memory>

namespace {

struct Widget {
    int value;
};

auto read(const std::shared_ptr<Widget>& widget) -> int {
    return widget->value;
}

struct Owner {
    std::shared_ptr<Widget> widget = std::make_shared<Widget>(Widget{3});
};

} // namespace

auto main() -> int {
    const Owner owner;
    return read(owner.widget) == 3 ? 0 : 1;
}
```

A second ownership bug that no tool flags: passing `u.get()` into a new owning `unique_ptr`, which frees the object twice. The research observed ASan's `attempting double-free` report for it, but the run is not repeatable here, so treat it as a review item. `misc-uniqueptr-reset-release` covers only the `reset(x.release())` shape.

### Dangling views, references and pointers

A returned reference or pointer to a local is ENFORCED: g++ `-Wreturn-local-addr`, clang++ `-Wreturn-stack-address` and `clang-analyzer-core.StackAddressEscape` all flag it. A `string_view` or `span` made from a temporary is PARTIALLY covered. g++ 16.2 flagged none of those forms. clang++ flags a returned view of a temporary with `-Wdangling-gsl`, and `bugprone-dangling-handle` flags some shapes. So the gate must build with clang and run clang-tidy, or these ship. A `string_view` stored in a member or a variable from a temporary is flagged by nothing, and ASan finds it as `heap-use-after-free`.

Fix it by making the type that stores the data own it (`std::string name`). Otherwise make the borrow obvious in the signature, and have the caller keep the owner alive in a named variable. Pass a view only into a call that finishes before the owner dies.

```cpp
// good slug=dangling_view_good
#include <string>
#include <string_view>
#include <utility>

namespace {

auto make_text() -> std::string {
    std::string text(64, 'x');
    return text;
}

struct Named {
    std::string name;
    explicit Named(std::string text) : name(std::move(text)) {}
};

auto first_char(std::string_view text) -> char {
    return text.front();
}

} // namespace

auto main() -> int {
    const Named named(make_text());
    return first_char(named.name) == 'x' ? 0 : 1;
}
```

```cpp
// bad-gate gate=compiler slug=dangling_view_returned
#include <string>
#include <string_view>

namespace {

auto make_text() -> std::string {
    std::string text(64, 'x');
    return text;
}

auto text_view() -> std::string_view {
    return make_text();
}

} // namespace

auto main() -> int {
    return text_view().empty() ? 1 : 0;
}
```

The block above fails on clang++ 22.1.8 only, with `-Wreturn-stack-address` (the research also lists `-Wdangling-gsl` for the variable form). The next block stores the view in a member. It compiles clean through the whole gate, and the ASan run exits 1 with `heap-use-after-free`. The string is 64 characters long so that it lives on the heap and not in the small-string buffer.

```cpp
// bad-behavior sanitizer=asan slug=dangling_view_bad
#include <string>
#include <string_view>

namespace {

auto make_text() -> std::string {
    std::string text(64, 'x');
    return text;
}

struct Named {
    std::string_view name;
    explicit Named(std::string_view text) : name(text) {}
};

} // namespace

auto main() -> int {
    const Named named(make_text());
    return named.name.front() == 'x' ? 0 : 1;
}
```

A function that returns its argument by reference is the same defect: `const int& r = ref_temp(5);` is flagged by g++ `-Wdangling-reference` and clang++ `-Wdangling-gsl`, and `std::max(1, 2)` bound to a `const int&` warns on both.

A range-for over a temporary's member did not dangle on GCC 16.2 or Clang 22.1.8 in C++17, C++20 or C++23, and no tool warned. P2718 makes the temporary live for the whole loop in C++23, but the compiler version that adopted it is **UNVERIFIED**, so bind the owner to a named local when the code must build with older compilers.

### Moves

The tools cover moves well. `bugprone-use-after-move` and `clang-analyzer-cplusplus.Move` flag a read after a move. `-Wpessimizing-move` on both compilers flags `return std::move(local)`, which blocks copy elision. `performance-move-const-arg` flags `std::move` of a const object, which copies. `bugprone-move-forwarding-reference` flags `std::move` on a `T&&` parameter, where `std::forward` belongs. `modernize-pass-by-value` flags a by-value parameter that is copied into a member instead of moved. `performance-noexcept-move-constructor` flags a move constructor without `noexcept`, which makes `vector` copy on growth. A `const` data member disables the move; the check `cppcoreguidelines-avoid-const-or-ref-data-members` flags it but is off in the shipped baseline.

The judgment point no tool decides is the sink style. A constructor or setter that stores takes the value by value and moves once. A function that only reads takes `const T&`.

```cpp
// good slug=use_after_move_good
#include <cstddef>
#include <string>
#include <utility>

namespace {

class Label {
public:
    explicit Label(std::string text) : text_(std::move(text)) {}
    [[nodiscard]] auto size() const -> std::size_t { return text_.size(); }

private:
    std::string text_;
};

} // namespace

auto main() -> int {
    std::string text = "label";
    const Label label(std::move(text));
    return label.size() == 5 ? 0 : 1;
}
```

```cpp
// bad-gate gate=tidy slug=use_after_move_bad
#include <cstddef>
#include <utility>
#include <vector>

namespace {

auto total_size() -> std::size_t {
    std::vector<int> first{1};
    const auto second = std::move(first);
    return first.size() + second.size();
}

} // namespace

auto main() -> int {
    return total_size() == 1 ? 0 : 1;
}
```

```cpp
// bad-gate gate=compiler slug=use_after_move_return
#include <string>
#include <utility>

namespace {

auto name() -> std::string {
    std::string text = "x";
    return std::move(text);
}

} // namespace

auto main() -> int {
    return name().empty() ? 1 : 0;
}
```

```cpp
// bad-gate gate=tidy slug=use_after_move_const
#include <string>
#include <utility>

namespace {

auto copy_of() -> std::string {
    const std::string text = "x";
    std::string moved = std::move(text);
    return moved;
}

} // namespace

auto main() -> int {
    return copy_of().empty() ? 1 : 0;
}
```

### Special members and slicing

Follow the rule of zero: a class that owns nothing by hand declares no special members. A class that declares one declares all five. `cppcoreguidelines-special-member-functions` flags the rest. A polymorphic base deletes copy and move, or defaults them on purpose, and objects are held by `unique_ptr<Base>`. `cppcoreguidelines-virtual-class-destructor` and `-Wnon-virtual-dtor` flag a missing virtual destructor, and `cppcoreguidelines-pro-type-member-init` flags uninitialised members.

Slicing is flagged by `cppcoreguidelines-slicing` only on the direct copy `Shape s = square;`. Slicing through a container, `std::vector<Shape> v; v.push_back(Square{});`, compiled clean under every tool and is a review item. A `Base` parameter taken by value is flagged only as `performance-unnecessary-value-param`, which is the wrong reason, and the warning disappears once the function mutates it.

```cpp
// good slug=special_members_good
#include <string>
#include <vector>

namespace {

struct Buffer {
    std::vector<char> bytes;
    std::string label;
};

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
    [[nodiscard]] auto area() const -> int override { return 4; }
};

} // namespace

auto main() -> int {
    const Buffer buffer{std::vector<char>(4, 'a'), "buf"};
    const Square square;
    return buffer.bytes.size() == 4 && square.area() == 4 ? 0 : 1;
}
```

```cpp
// bad-gate gate=tidy slug=special_members_bad
#include <cstddef>

namespace {

class Buffer {
public:
    explicit Buffer(std::size_t size) : data_(new char[size]), size_(size) {}
    ~Buffer() { delete[] data_; }
    [[nodiscard]] auto size() const -> std::size_t { return size_; }

private:
    char* data_;
    std::size_t size_;
};

} // namespace

auto main() -> int {
    const Buffer buffer(4);
    return buffer.size() == 4 ? 0 : 1;
}
```

```cpp
// bad-gate gate=tidy slug=special_members_slicing
namespace {

class Shape {
public:
    Shape() = default;
    Shape(const Shape&) = default;
    auto operator=(const Shape&) -> Shape& = default;
    Shape(Shape&&) = default;
    auto operator=(Shape&&) -> Shape& = default;
    virtual ~Shape() = default;
    [[nodiscard]] virtual auto area() const -> int { return 0; }
};

class Square final : public Shape {
public:
    [[nodiscard]] auto area() const -> int override { return 4; }
};

auto sliced_area() -> int {
    const Square square;
    const Shape shape = square;
    return shape.area();
}

} // namespace

auto main() -> int {
    return sliced_area() == 4 ? 0 : 1;
}
```

### Iterator and reference invalidation

A reference, pointer or iterator into a container dies when the container reallocates, and `erase` invalidates iterators from the erased position. `map::operator[]` inserts a default value when used as a read. All four forms compiled clean under g++, clang++ and the full tidy set. The only check that fires on indexing is `cppcoreguidelines-pro-bounds-avoid-unchecked-container-access`, and it fires on every `operator[]` including a harmless `std::map` read, so the shipped baseline turns it off. What finds these defects at run time:

| Case | `-fsanitize=address` | `-D_GLIBCXX_DEBUG` | `-D_GLIBCXX_ASSERTIONS` |
| --- | --- | --- | --- |
| Reference held across `push_back` | `heap-use-after-free` | not caught, references are not tracked | not caught |
| `push_back` inside range-for | `heap-use-after-free` | `attempt to increment a singular iterator` | not tested |
| `erase(it)` then `++it` | not caught, no reallocation | `attempt to increment a singular iterator` | not tested |
| `v[1]` out of range on size 1 | `heap-buffer-overflow` | `attempt to subscript container with out-of-bounds index` | assertion `__n < this->size()` failed |

Some of these runs aborted before the research stopped running aborting programs, so the table records the diagnostic text the sanitizer or library printed and not an exit code. Use the sanitizer tier plus the libstdc++ debug mode in at least one test build. Prefer `std::erase_if` (C++20) and `find` to a hand-written erase loop or `operator[]`.

```cpp
// good slug=invalidation_good
#include <map>
#include <optional>
#include <string>
#include <vector>

namespace {

auto last_after_push(std::vector<int>& values) -> int {
    values.push_back(4);
    return values.back();
}

auto lookup(const std::map<std::string, int>& table, const std::string& key) -> std::optional<int> {
    const auto found = table.find(key);
    if (found == table.end()) {
        return std::nullopt;
    }
    return found->second;
}

} // namespace

auto main() -> int {
    std::vector<int> values{1, 2, 3};
    const std::map<std::string, int> table{{"a", 1}};
    return last_after_push(values) == 4 && !lookup(table, "b").has_value() ? 0 : 1;
}
```

```cpp
// bad-behavior sanitizer=asan slug=invalidation_bad
#include <vector>

auto main() -> int {
    std::vector<int> values{1, 2, 3};
    const int& first = values[0];
    values.push_back(4);
    return first == 1 ? 0 : 1;
}
```

### auto that copies

Write `auto&`, `const auto&` or plain `auto` on purpose. `performance-for-range-copy` and `-Wrange-loop-construct` flag a range-for copy that is only read. A copy that is then mutated is flagged by nothing, and the program silently edits the copy. `auto first = v[0];` on a `std::vector<bool>` also compiled clean: `auto` captures a proxy that still refers to the vector. Never write plain `auto` on an element when the next line mutates it and the element was meant.

```cpp
// good slug=auto_copy_good
#include <string>
#include <vector>

auto main() -> int {
    std::vector<std::string> values{"a"};
    auto& first = values.front();
    first += 'x';
    return values.front() == "ax" ? 0 : 1;
}
```

```cpp
// bad-behavior slug=auto_copy_bad
#include <string>
#include <vector>

auto main() -> int {
    std::vector<std::string> values{"a"};
    auto first = values.front();
    first += 'x';
    return values.front() == "ax" ? 0 : 1;
}
```

```cpp
// bad-gate gate=tidy slug=auto_copy_loop
#include <cstddef>
#include <string>
#include <vector>

auto main() -> int {
    const std::vector<std::string> values{"ab", "cd"};
    std::size_t total = 0;
    for (auto text : values) {
        total += text.size();
    }
    return total == 4 ? 0 : 1;
}
```

### Lambda captures that outlive their scope

Never use `[&]` in a lambda that is returned, stored or sent to another thread. Copy or move what it needs. `clang-analyzer-core.StackAddressEscape` flags a `[&]` or `[&x]` lambda returned through `std::function`. It does not flag `[this]` in a lambda that outlives its object, a detached thread, or a callback stored elsewhere, and none of those shapes is flagged by a compiler either. ASan reports the first case as `stack-use-after-return`, and TSan reports a detached thread that reads a member of a dead object as a data race. In C++20, `[=]` capturing `this` is a reference in disguise and is deprecated; the research did not check whether g++ and clang++ warn about it, so that is **UNVERIFIED**.

```cpp
// good slug=lambda_capture_good
#include <functional>

namespace {

auto make_counter(int start) -> std::function<int()> {
    return [start] { return start; };
}

} // namespace

auto main() -> int {
    return make_counter(1)() == 1 ? 0 : 1;
}
```

```cpp
// bad-gate gate=tidy slug=lambda_capture_bad
#include <functional>

namespace {

auto make_counter(int start) -> std::function<int()> {
    return [&] { return start; };
}

} // namespace

auto main() -> int {
    return make_counter(1)() == 1 ? 0 : 1;
}
```

The next two blocks compile clean through the whole gate. The first returns a `[this]` lambda that dies with its object. The second detaches a thread that increments a local through a reference. Neither is run here, because the outcome depends on thread timing.

```cpp
// bad-behavior slug=lambda_capture_this
#include <functional>

namespace {

struct Counter {
    int value = 1;
    auto reader() -> std::function<int()> {
        return [this] { return value; };
    }
};

} // namespace

auto main() -> int {
    std::function<int()> reader;
    {
        Counter counter;
        reader = counter.reader();
    }
    return reader() == 1 ? 0 : 1;
}
```

```cpp
// bad-gate gate=tidy slug=lambda_capture_detach
#include <thread>

namespace {

void start() {
    int count = 0;
    std::thread worker([&] { ++count; });
    worker.detach();
}

} // namespace

auto main() -> int {
    start();
    return 0;
}
```

## Suppression rules for code you write or change

Five rules bind every line the agent writes or changes, and no project setting turns them off. Each says plainly what a tool enforces. `check_suppressions.sh` in this skill is the tool for rules 1 to 4. It reads files, not meaning, so a human or the agent still decides whether a reason is true.

1. **`NOLINT` names a real check, at the narrowest scope, with a reason after a colon.** Enforcement: the script enforces the check list, the reason and that the name is a check `clang-tidy -list-checks` knows. It does not enforce scope. clang-tidy itself enforces none of it. Measured on clang-tidy 22.1.8: a bare `// NOLINT`, `// NOLINT(*)` and a named check all silence the line with no diagnostic, and there is no check and no option that requires a reason or reports an unused `NOLINT`. Write `// NOLINT(check-name): reason`. Use `NOLINTNEXTLINE(check): reason` when the line is long, and put it where clang-tidy reports the diagnostic, which is the line number in the diagnostic and not the start of the statement. Never use a file-wide `NOLINTBEGIN` around a whole function body.
2. **No `#pragma GCC diagnostic` or `#pragma clang diagnostic` suppression in a header.** It leaks into every file that includes the header. Measured: with `#pragma GCC diagnostic ignored "-Wunused-parameter"` in a header, g++ stayed silent about an unused parameter in an including source file, and warned once the pragma was gone. Enforcement: the script flags a diagnostic or warning pragma in a header. Use `push` and `pop` around a single statement, with a comment, in a `.cpp` only.
3. **No `-Wno-` flag added to pass the gate.** No compiler and no clang-tidy check can lint a project's own flag list. Enforcement: the script flags `-Wno-` and `/wd` in CMake and make files. The same rule covers `-w` and `-Wno-error`. The script flags `-Wno-error`, because it starts with `-Wno-`, but it does not flag `-w`; only the resolver's weak-gate note catches `-w`, and only in a CMake preset.
4. **Every `reinterpret_cast`, `const_cast`, `memcpy` and placement `new` carries `// INVARIANT:` directly above it,** naming what must be true and who guarantees it. C++ has no `unsafe` block, so this comment is the only marker. Enforcement: the script checks that the comment exists on the line above, never that it is correct. No clang-tidy check reads comments: six construct checks were run, each fires on every use, and none can require the comment. `cppcoreguidelines-pro-type-const-cast` flags a cast that removes `const`. Prefer `std::bit_cast` (C++20), `std::span` with `.subspan()`, `std::unique_ptr` and containers, `std::atomic` instead of `volatile` for threads, and `std::variant` instead of a union, since none of these needs the comment. `std::memcpy` into an object avoids a pointer cast but still needs the comment: the script flags every `memcpy(` call without `// INVARIANT:` on the line above.
5. **No `catch (...)` that swallows an error.** Enforcement: `bugprone-empty-catch` flags the empty form and the comment-only form only. A block with one statement passes, so `catch (...) { ++count; }` and a catch that logs a generic message and continues are not flagged. Acceptable `catch (...)` bodies rethrow, wrap with `std::throw_with_nested`, or translate the error at a boundary. The default config sets `IgnoreCatchWithKeywords` to `TODO;FIXME;expected`, so a comment containing one of those words also passes.

The first block shows a replacement that needs no comment. The second shows the comment alone, which is all the shipped baseline needs, because it turns `cppcoreguidelines-pro-type-reinterpret-cast` off. Both passed `check_suppressions.sh` (exit 0) in a run on them.

```cpp
// good slug=bit_cast_good
#include <array>
#include <bit>
#include <cstdint>

auto main() -> int {
    const auto bytes = std::bit_cast<std::array<unsigned char, 4>>(std::uint32_t{1});
    return bytes.size() == 4 ? 0 : 1;
}
```

```cpp
// illustrative slug=invariant_comment
const unsigned char* as_bytes(const void* ptr) {
    // INVARIANT: `ptr` points to at least one live object; unsigned char may alias any object.
    return reinterpret_cast<const unsigned char*>(ptr);
}
```

A project that enables the cast check must also suppress it, and the script's placement rule makes that awkward. `// INVARIANT:` must be on the line directly above the cast, so a `NOLINTNEXTLINE` comment cannot sit between them: the script reports `missing-invariant` for it (exit 1 in a run). A trailing `NOLINT(cppcoreguidelines-pro-type-reinterpret-cast): reason` is 43 characters of check name before the reason, so it rarely fits in the 100-column limit of `example.clang-format`, and clang-format wraps it.

The form below passes the script (exit 0), is stable under clang-format, and suppressed the check in a clang-tidy run: put a `NOLINTBEGIN` with the reason above the `INVARIANT` line and a `NOLINTEND` after the statement. The scope is one statement. `NOLINTEND` is exempt from the script.

```cpp
// illustrative slug=invariant_nolint_block
const unsigned char* as_bytes(const void* ptr) {
    // NOLINTBEGIN(cppcoreguidelines-pro-type-reinterpret-cast): byte view of an object
    // INVARIANT: `ptr` points to at least one live object; unsigned char may alias any object.
    return reinterpret_cast<const unsigned char*>(ptr);
    // NOLINTEND(cppcoreguidelines-pro-type-reinterpret-cast)
}
```

Run the script from the repository root, and use `--changed-since` so a project's old lines never fail the gate:

```bash
check_suppressions.sh --changed-since origin/main src include tests
```

It exits 0 when clean, 1 when there are findings, and 2 when it cannot run. Rules it reports: `bare-nolint`, `nolint-no-reason`, `nolint-unknown-check`, `pragma-in-header`, `wno-flag` and `missing-invariant`.

### A NOLINT can fail silently

The name in a `NOLINT` must match the name clang-tidy prints in the diagnostic, not an alias. Measured on clang-tidy 22.1.8: `// NOLINTNEXTLINE(bugprone-unchecked-string-to-number-conversion)` did not suppress, because the warning is reported as `cert-err34-c`. A typo such as `NOLINT(no-such-check)` also does not suppress and raises no error. The script's `nolint-unknown-check` rule catches a name clang-tidy does not know. It cannot catch a valid alias, because an alias is a real check name. So copy the check name from the diagnostic. Text after the colon is ignored by clang-tidy, and `NOLINT(cert-*)` globs work, but the script rejects a glob list without a reason.

`NOLINT` comments are invisible to the compiler. Compiler warnings are controlled by flags, `[[maybe_unused]]` and a scoped `#pragma ... push/pop`, never by `NOLINT`. To relax a check for a whole project, edit `Checks:` in `.clang-tidy` where review sees it, and never to make a gate pass.

## Behavior the gate does not catch

These defects compiled clean under g++, clang++ and the strict clang-tidy set. The runtime column says what finds each one later. Review for them by hand.

| # | Defect | Static tools | Runtime tool that finds it |
| --- | --- | --- | --- |
| 1 | `const shared_ptr<T>&` or `const unique_ptr<T>&` parameter, or `shared_ptr` where one owner exists | none | none |
| 2 | `unique_ptr(other.get())` double ownership | none for this form | ASan double-free |
| 3 | `string_view` or `span` member or variable bound to a temporary | clang `-Wdangling-gsl` catches direct locals only; members: none | ASan use-after-free |
| 4 | `auto x = v.front(); x.mutate();` meant to edit the element | none | none (silent wrong result) |
| 5 | Reference or iterator invalidated by `push_back`, `erase`, `insert` | none | ASan (reallocation), `_GLIBCXX_DEBUG` (iterators) |
| 6 | `map::operator[]` used as a read | none useful | none |
| 7 | Slicing through a container, `v.push_back(Derived{})` | none | none |
| 8 | `[this]` lambda or detached thread outliving its owner | none | ASan, TSan |
| 9 | Choosing a by-value sink over `const T&` | none | none |
| 10 | Signed overflow; unsigned wrap on `size_t` subtraction | none | UBSan signed (clang adds unsigned) |
| 11 | Float `==` where `-Wfloat-equal` is off | `-Wfloat-equal` only | none |
| 12 | `catch (...) { ++count; }` swallowing an error | `bugprone-empty-catch` passes it | none |
| 13 | `assert` guarding input, gone in a Release build | `bugprone-assert-side-effect` covers side effects only | none |
| 14 | `NOLINT` bare, wildcard, mistyped, or missing a reason | none (the script covers it) | none |
| 15 | Quadratic scan where a lookup structure would do; front erase of a `std::vector` in a loop | none | profiler |
| 16 | Unbounded growth: `std::string +=` in a loop without `reserve`; `shared_ptr` cycles | none for the first (`performance-inefficient-string-concatenation` covers `a + b + c` chains and was not tested, **UNVERIFIED**) | LeakSanitizer finds cycles |

Items 15 and 16 were listed but not measured for C++. The weighting is the headline: the tools catch syntax-shaped mistakes (raw `new`, moves, special members) and miss lifetime and aliasing mistakes (invalidation, `[this]`, parts of dangling views). The static gate is necessary and not sufficient.

## Outdated habits a model writes

These are legal and flagged. Every row fired on `-std=c++23` with the named `modernize-*`, `performance-*`, `readability-*` or other check. Some of these checks are off in the shipped baseline, so a row can fire in a project whose config enables it and stay quiet under the shipped one.

| Outdated habit | Replacement | Check that flags it |
| --- | --- | --- |
| `typedef unsigned long ulong_t;` | `using ulong_t = unsigned long;` | `modernize-use-using` |
| `NULL` or `0` as a pointer | `nullptr` | `modernize-use-nullptr` |
| `std::bind(add, 1, _1)` | a lambda | `modernize-avoid-bind` |
| `std::endl` | `'\n'` | `performance-avoid-endl` |
| `std::printf("%d\n", n)` | `std::println("{}", n)` at C++23, `std::format` at C++20 | `modernize-use-std-print` |
| `for (size_t i = 0; i < v.size(); ++i)` over a container | range-for or an algorithm | `modernize-loop-convert` |
| `P() {}` or `~P() {}` | `= default` | `modernize-use-equals-default` |
| `virtual void f();` in a derived class | `void f() override;` | `modernize-use-override` |
| `std::unique_ptr<int> p(new int(1))` | `std::make_unique<int>(1)` | `modernize-make-unique` |
| `T(const T&) = delete;` in the private section, or `DISALLOW_COPY` macros | public `= delete` | `modernize-use-equals-delete`, `modernize-replace-disallow-copy-and-assign-macro` |
| `enum Color { Red }` | `enum class Color { Red }` | `cppcoreguidelines-use-enum-class` |
| `int arr[3];` | `std::array<int, 3>` | `modernize-avoid-c-arrays`, off in the shipped baseline |
| `v.size() == 0` | `v.empty()` | `readability-container-size-empty` |
| `int(3)` redundant cast | drop it | `modernize-avoid-c-style-cast`, `readability-redundant-casting` |
| `#define N 3` | `constexpr int kN = 3;` or an `enum` | `modernize-macro-to-enum`; `cppcoreguidelines-macro-usage` is off in the shipped baseline |
| C-style cast `(int)d` | `static_cast<int>(d)` | `-Wold-style-cast`, `google-readability-casting` |
| `std::auto_ptr` | `std::unique_ptr` | no lint; removed in C++17, but see the versions document for what libstdc++ 16 still accepts |

Not flagged: `std::count(v.begin(), v.end(), 3)` produced no `modernize-*` diagnostic in 22.1.8. At C++20 and later prefer `std::ranges::` algorithms; nothing checks it. Other legal defaults with a partial tool: a header that depends on a transitive include compiles until it does not, and `misc-include-cleaner` flags it. Throwing `throw 1` is flagged by `bugprone-std-exception-baseclass`. A throwing namespace-scope initializer is flagged by `cert-err58-cpp`, an alias of `bugprone-throwing-static-initialization` in 22.1.8, even for a `const std::string`, so treat it as a prompt to use a function-local static. Cross-translation-unit initialisation order is NOT CAUGHT.

## Numeric hazards

`static_cast` narrowing is silent by design: it is the explicit opt-in. So the narrowing rule here is weaker than Rust's `as` rule, where pedantic lints catch it. Use `static_cast<T>(x)` only after the range is proven, and otherwise use a checked conversion. The portable plan is a small in-repo `checked_cast` that returns `std::optional` or throws, because GSL's `gsl::narrow` is not installed here and its availability to a project build is **UNVERIFIED**.

| Hazard | Compile time | clang-tidy | Runtime |
| --- | --- | --- | --- |
| Float `==` or `!=` | `-Wfloat-equal` on both compilers. It is in neither `-Wall` nor `-Wextra` nor `-Wpedantic` | none | none |
| Signed overflow (UB) | none for non-constants | none | UBSan `-fsanitize=signed-integer-overflow`; `-ftrapv` aborts with no message |
| `a + 1 < a` overflow check | none | none | at `-O2` g++ and clang++ both return `0` for `INT_MAX`, the check folded away; `-fwrapv` returns `1` |
| Unsigned wrap (defined) | `-Wsign-conversion` for mixed signedness; `a - b` on `size_t` is silent | none | clang only: `-fsanitize=unsigned-integer-overflow`; g++ has no equivalent (**UNVERIFIED** on 16.2) |
| Narrowing in brace-init, `int i{l}` | clang++: hard error; g++: a warning for non-constants, an error for a constant that does not fit | `bugprone-narrowing-conversions` | none |
| Implicit narrowing `return l;` | `-Wconversion` (g++), `-Wshorten-64-to-32` (clang) | `bugprone-narrowing-conversions` | none |
| Float to int `static_cast<int>(d)` | silent (explicit) | none | `-fsanitize=float-cast-overflow` (not tested, **UNVERIFIED**) |
| Signed shift `1 << a` | `-Wshift-overflow` for constants only | `bugprone-signed-bitwise` | UBSan `-fsanitize=shift` (not tested, **UNVERIFIED**) |

Put `-Wfloat-equal` in the warning set when the project accepts it; the strict warnings shipped with this skill do not include it, and the doc-example harness does not pass it. Never use `-fwrapv` as a fix, since it hides the bug. Write overflow checks before the arithmetic, `a == std::numeric_limits<int>::max()`, or use `__builtin_add_overflow`. The C++26 saturating-arithmetic family is **UNVERIFIED** on these compilers.

```cpp
// illustrative slug=float_equal
bool feq(double a, double b) {
    return a == b; // -Wfloat-equal on g++ and clang++, not in -Wall -Wextra
}

bool near(double a, double b, double tolerance) {
    return std::abs(a - b) <= tolerance; // tolerance chosen for the domain, named, stated
}
```

The overflow check folded away is the defect UBSan reports when the input is `INT_MAX`. The input comes from `argc` so that the compiler cannot fold it. The UBSan run exits 1.

```cpp
// bad-behavior sanitizer=ubsan slug=signed_overflow_check
#include <limits>

namespace {

auto would_overflow(int value) -> bool {
    return value + 1 < value;
}

} // namespace

auto main(int argc, char** /*argv*/) -> int {
    return would_overflow(std::numeric_limits<int>::max() - 1 + argc) ? 1 : 0;
}
```

```cpp
// good slug=overflow_check_good
#include <limits>

namespace {

auto would_overflow(int value) -> bool {
    return value == std::numeric_limits<int>::max();
}

} // namespace

auto main(int argc, char** /*argv*/) -> int {
    return would_overflow(std::numeric_limits<int>::max() - 1 + argc) ? 0 : 1;
}
```

## What this means for a gate run

Run the sanitizer tier on tests: ASan plus UBSan in one build, and TSan in a separate build, since TSan and ASan cannot be combined. The sanitizers closed the defects that no static tool did in the corpus. Build with `-D_GLIBCXX_ASSERTIONS` in debug builds and `-D_GLIBCXX_DEBUG` in at least one test build when the project uses libstdc++. Require clang in the gate even when the project builds with g++, because g++ 16.2 missed the `string_view` and `span` dangling forms that clang flags. Set `HeaderFilterRegex` in `.clang-tidy`, or the header rules do nothing: `google-build-using-namespace` never reports in a header outside the filter. For the concurrency and error-handling traps, see the concurrency and errors documents.

## When the project's rules differ

The eight traps and the five suppression rules apply to every line the agent writes or changes, whatever the project's configuration says. A project's own `.clang-tidy`, `.clang-format`, declared standard, exception policy or style guide decide the rest: which checks run, how code is laid out, which standard the replacements may use, and whether `catch` is allowed at all. Use `std::ranges`, `std::println` or `std::erase_if` only when the declared standard has them. An existing project pattern that breaks a rule here, such as a bare `NOLINT`, a `-Wno-` flag, a raw owning `new` or a `[this]` capture, is reported once as a note and left alone. Do not rewrite it and do not copy it into new code. When the project allows an unsafe form, such as `using namespace std` in a header, follow the project, write the safe local form where you can, and say so once. Never edit a project's `.clang-tidy`, flags or presets to make a check pass.
