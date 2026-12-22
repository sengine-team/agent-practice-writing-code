# C++ serialization: JSON, TOML, wire formats and view lifetimes

Two serialization hazards from the research on 2026-10-19 pass every check it ran. Glaze 9.0.0 **rejects unknown JSON keys by default**, the opposite of serde, so a payload with one extra field fails to parse (`err=index 27: unknown_key` in a real build). And a simdjson 5.0.5 `std::string_view` into a document silently changes when the same parser parses the next document: the view read `alice`, then `bobby`, with AddressSanitizer silent and no compiler or clang-tidy warning. This document picks one default library per job, explains the borrowed versus owning parse, and lists what a model gets wrong.

## Unknown keys: Glaze rejects them, serde ignores them

Do not carry the serde habit over. In Rust, serde skips fields it does not know. In Glaze 9.0.0, `error_on_unknown_keys` is true by default, so parsing `{"retries":5,"name":"bob","extra":1}` into a struct without `extra` fails. The research built Glaze, nlohmann/json and CLI11 together with g++ 16.2.1 (`-std=c++23 -Wall -Wextra -Wpedantic -Werror`) and observed:

```text
discarded=false retries=5
glaze: {"retries":5,"name":"bob"} err=index 27: unknown_key
lenient err=false retries=6
```

For a payload from a producer you do not control, set `glz::opts{.error_on_unknown_keys = false}`. For a config file the program owns, keep the default, because a typo in a key should fail loudly. Glaze 9.0.0 also changed the MessagePack and CBOR wire format, so structs are keyed maps now. Pin the version for any stored data (release notes, 2026-09-24).

The package manager here has Glaze 8.3.0 installed, not 9.0.0. The block below was compiled with g++ 16.2.1 `-std=c++23 -Wall -Wextra` against 8.3.0 and run once outside the harness. It exited 0, so strict rejected the extra key and lenient accepted it (observation on 2026-10-19, not a research measurement). The block is `illustrative` because the repository's include-cleaner check cannot map `glaze.hpp` to the names used. The behavior in the output above is the research's real-build result with 9.0.0.

```cpp
// illustrative slug=glaze_unknown_keys_sketch std=23
#include <glaze/glaze.hpp>
#include <string>

struct Settings {
    int retries = 3;
    std::string name;
};

auto main() -> int {
    const std::string text = R"({"retries":5,"name":"bob","extra":1})";

    Settings strict;
    const auto strict_error = glz::read_json(strict, text);

    Settings lenient;
    constexpr glz::opts options{.error_on_unknown_keys = false};
    const auto lenient_error = glz::read<options>(lenient, text);

    const bool strict_rejects = static_cast<bool>(strict_error);
    const bool lenient_accepts = !static_cast<bool>(lenient_error) && lenient.retries == 5;
    return strict_rejects && lenient_accepts ? 0 : 1;
}
```

## Borrowed and owning parses

A borrowed parse returns views into the input. It is fast and its results live exactly as long as the input buffer. This is the C++ analogue of serde's `#[serde(borrow)]`. An owning parse copies, so its results outlive the input. Choose per call, and make the lifetime visible in the type.

| Library | Result owns its data? | Lifetime rule |
| --- | --- | --- |
| nlohmann/json | yes | Safe to outlive the input. `parse(..., nullptr, false)` returns a "discarded" value instead of throwing. |
| simdjson ondemand | no | Needs a `padded_string` input. Strings are views. The views live in the parser's buffer, and the next `iterate()` on the same parser overwrites them. |
| Glaze | into your struct | `std::string_view` members borrow from the input. Use `std::string` members unless the input outlives the struct. |
| toml++ | yes, nodes own | `value<std::string_view>` borrows from the node. |

The next block uses only the standard library. It reads a key out of a line and keeps a `std::string_view` after the line's `std::string` is gone. The string is longer than the small-string buffer, so its characters live on the heap and AddressSanitizer reports a heap-use-after-free. The harness builds it with `-fsanitize=address` and requires a positive exit code.

```cpp
// bad-behavior sanitizer=asan slug=borrowed_view_outlives_input_bad
#include <memory>
#include <string>
#include <string_view>

namespace {

auto key_of(std::string_view line) -> std::string_view {
    return line.substr(0, line.find('='));
}

} // namespace

auto main() -> int {
    auto input =
        std::make_unique<std::string>("a_key_long_enough_to_leave_the_small_string_buffer=value");
    const std::string_view key = key_of(*input);
    input.reset();
    return key.front() == 'a' ? 0 : 1;
}
```

The fix is to copy what must outlive the buffer, or to keep the buffer alive as long as the views. The block copies the key into a `std::string`. The harness runs it.

```cpp
// good slug=owned_key_good
#include <memory>
#include <string>
#include <string_view>

namespace {

auto key_of(std::string_view line) -> std::string {
    return std::string{line.substr(0, line.find('='))};
}

} // namespace

auto main() -> int {
    auto input =
        std::make_unique<std::string>("a_key_long_enough_to_leave_the_small_string_buffer=value");
    const std::string key = key_of(*input);
    input.reset();
    return key == "a_key_long_enough_to_leave_the_small_string_buffer" ? 0 : 1;
}
```

Tools catch the simple form of this mistake. In the research, `bugprone-dangling-handle` (clang-tidy 22.1.8) flagged `std::string_view v = make_string();` with "std::basic_string_view outlives its value", and clang++ `-Wdangling-gsl` flagged it. g++ 16.2.1 with `-Wall -Wextra -O2` did not warn on the same code. [cpp-antipatterns.md](cpp-antipatterns.md) has the full set of view and invalidation traps.

## simdjson: copy before the next `iterate()`

The research reused one simdjson 5.0.5 parser for two documents with g++ 16.2.1 and AddressSanitizer on. The view taken from the first document read `alice`. After `parser.iterate(b)` it read `bobby`. Nothing flagged it: the compiler, clang-tidy and ASan were all silent, and the research recorded that no check it ran sees this case. So the rule is a habit. Copy the string before the next `iterate()` on that parser, or use one parser per document. Pass a `padded_string`, not an unpadded `std::string`.

The sketch below is the library's documented API and is unverified here, because simdjson is not installed. It is shown as plain text and not as a marked C++ block, because the example harness cannot skip a missing `simdjson.h`. The silent overwrite is the research's real-build result.

```text
#include <simdjson.h>
#include <string>
#include <string_view>

auto first_name_then_reuse() -> std::string {
    simdjson::ondemand::parser parser;
    const simdjson::padded_string first = R"({"name":"alice"})"_padded;
    const simdjson::padded_string second = R"({"name":"bobby"})"_padded;

    auto doc_a = parser.iterate(first);
    const std::string_view view = doc_a["name"].get_string().value();
    // Copy NOW. The next iterate() on this parser overwrites the view's bytes.
    std::string owned{view};

    auto doc_b = parser.iterate(second);
    static_cast<void>(doc_b);
    return owned;
}
```

## Choosing a library

One default per job. Versions are from the GitHub API on 2026-10-19. A library absent from this table is not a violation.

| Job | Default | Use the alternative when | Version | License | Header-only? | CMake target | Floor |
| --- | --- | --- | --- | --- | --- | --- | --- |
| JSON | nlohmann/json | large or hot documents: simdjson. Typed structs at speed: Glaze | 3.12.0 (2025-04-11) | MIT | yes | `nlohmann_json::nlohmann_json` | C++11 |
| JSON, fast | simdjson | the document is large or the path is hot | 5.0.5 (2026-10-14) | Apache-2.0 | single header or compiled | `simdjson::simdjson` | C++11 core. Reflection and key selectors need C++20 |
| JSON, typed | Glaze | typed structs with no hand-written glue | 9.0.0 (2026-09-24) | MIT, unverified | yes | `glaze::glaze` | C++23 |
| Many formats | reflect-cpp | many formats from one struct | 0.26.0 (2026-10-18) | MIT, unverified | compiled | `reflectcpp::reflectcpp` | C++20 |
| TOML | toml++ | none | 3.4.0 (2023-10-13) | MIT | yes, optionally compiled | `tomlplusplus::tomlplusplus` | C++17 |
| YAML | yaml-cpp, only when forced | prefer TOML or JSON for a new format | 0.9.0 (2026-02-04) | MIT, unverified | compiled | `yaml-cpp::yaml-cpp` | C++11 |
| Schema'd wire | Protocol Buffers | zero-copy reads: FlatBuffers. Capability RPC: Cap'n Proto | v36.2 (2026-09-17) | BSD-3, unverified | compiled plus `protoc` | `protobuf::libprotobuf` | C++17, unverified |
| Zero-copy wire | FlatBuffers | | 25.12.19 (2026-02-06) | Apache-2.0, unverified | compiled plus `flatc` | `FlatBuffers::FlatBuffers` | C++11 |
| Capability RPC | Cap'n Proto | only with its RPC | 1.5.0 | MIT per the file headers | compiled plus `capnp` | `CapnProto::capnp` | C++17, unverified |
| Binary pack | msgpack-c (C++) | | cpp-9.0.0 (2026-08-25) | unverified | yes | `msgpack-cxx`, unverified | C++17 default, 20 supported |

Do not choose RapidJSON. Its last release is 1.1.0 from 2016-08-25, and training data favors it. Boost.JSON ships in Boost 1.92.0 as `Boost::json` and is reasonable when Boost is already a dependency. Its floor, C++11, is unverified. Installed here on 2026-10-19: toml++ 3.4.0, protobuf with `protoc`, msgpack-c, and Glaze 8.3.0 (not 9.0.0). Not installed: nlohmann/json, simdjson, Boost, CLI11 and Asio.

nlohmann/json is the default because it owns its data and lifetimes stay easy. It is slow, which is the price. Pin the tags below. They are the tags the research listed, and `SYSTEM` keeps third-party headers from tripping `-Werror`.

```cmake
include(FetchContent)
FetchContent_Declare(nlohmann_json
  GIT_REPOSITORY https://github.com/nlohmann/json.git
  GIT_TAG v3.12.0
  GIT_SHALLOW TRUE
  SYSTEM)
FetchContent_Declare(glaze
  GIT_REPOSITORY https://github.com/stephenberry/glaze.git
  GIT_TAG v9.0.0
  GIT_SHALLOW TRUE
  SYSTEM)
FetchContent_MakeAvailable(nlohmann_json glaze)
target_link_libraries(app PRIVATE nlohmann_json::nlohmann_json glaze::glaze)
# or: find_package(nlohmann_json 3.12.0 CONFIG REQUIRED)
```

Other tags: simdjson `v5.0.5`, reflect-cpp `v0.26.0`, toml++ `v3.4.0`, yaml-cpp `yaml-cpp-0.9.0`, protobuf `v36.2`, FlatBuffers `v25.12.19-2026-02-06-03fffb2`, Cap'n Proto `v1.5.0`, msgpack `cpp-9.0.0`, Boost `boost-1.92.0`.

## TOML with toml++

`toml::parse` throws `toml::parse_error` unless the library is built with exceptions off, in which case it returns a `parse_result`. The research verified that the error carries `description()` and `source().begin.line`. Parse at the edge of the program and turn the error into a message. The block below parses a bad document and reads the line number. The headers are the installed toml++ 3.4.0, which is header-only by default. The block is `illustrative` because the repository's include-cleaner check cannot map the umbrella header to the names used, so it is checked only for syntax and not run.

```cpp
// illustrative slug=toml_parse_error_sketch std=17
#include <string_view>
#include <toml++/toml.hpp>

auto main() -> int {
    constexpr std::string_view broken = "port = \n";
    try {
        const toml::table table = toml::parse(broken);
        static_cast<void>(table);
    } catch (const toml::parse_error& error) {
        return error.source().begin.line == 1 && !error.description().empty() ? 0 : 1;
    }
    return 1;
}
```

## What C++26 reflection changes

Reflection will remove the macros and hand-written glue models write today, such as `NLOHMANN_DEFINE_TYPE_INTRUSIVE`, `BOOST_DESCRIBE_STRUCT` and manual `to_json`. The state on 2026-10-19:

- g++ 16.2.1 compiled `-std=c++26 -freflection` code that used `<meta>`, `template for`, `std::meta::nonstatic_data_members_of` and `identifier_of`, and printed the members `x` and `y` of a struct. Verified.
- clang++ 22.1.8 rejects `-freflection` as an unknown argument. Verified.
- cppreference lists reflection as "16 (partial)" for GCC and nothing for Clang or MSVC (fetched 2026-10-19). It cites P2996R13.
- simdjson 5.0.0 notes say that when the compiler has reflection enabled, such as `g++ -std=c++26 -freflection` with GCC 16, simdjson detects it and the reflection-based functions become available. It also adds compile-time key selectors such as `for_each<"name","age">` for C++20 and later.

Glaze and reflect-cpp already reflect structs without macros through compiler techniques on C++20 and C++23. So do not require C++26 reflection. If you use it, gate it behind a feature-test macro check. The block cannot be compiled with the shipped toolchain checks, so no code is shown for it.

## Mistakes a model makes with serialization

1. Reads a missing key with `j["key"]`. On a non-const `nlohmann::json`, `operator[]` inserts `null`. `.at()` throws, and `.value("key", fallback)` is the safe read. Also parses with exceptions enabled in a path that must not throw.
2. Keeps a simdjson `string_view` past the next `iterate()` or past the `padded_string`, or passes an unpadded `std::string` where a `padded_string` is required.
3. Assumes unknown keys are ignored. Glaze errors by default.
4. Calls `toml::parse` and forgets that it throws `toml::parse_error`.
5. Uses `double` for 64-bit integers and loses precision, or checks `is_number_integer()` against `is_number_unsigned()` wrongly in nlohmann/json.
6. Picks RapidJSON because training data favors it.
7. Stores Glaze MessagePack or CBOR data without pinning the version.

## When the project's rules differ

A project that already uses a JSON, TOML, YAML or wire library wins. If it uses RapidJSON, Boost.JSON, protobuf or hand-written parsing, use that library for the new code, and do not add a second one beside it. Its unknown-key policy, ownership convention and generated-code layout are the project's too. A project's declared standard decides which libraries are possible, for example Glaze needs C++23. What stays fixed for code you write or change: do not keep a view into a buffer longer than the buffer, say which unknown-key policy a parse uses, and give every suppression a reason as [cpp-antipatterns.md](cpp-antipatterns.md) requires. Report an existing pattern that breaks these, such as a RapidJSON dependency or a parser-reuse bug, and leave it unless the task is to fix it. Never edit a project configuration to make a check pass.
