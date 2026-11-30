# C++ services: networking, shutdown, logging, text, time and containers

C++ has no standard networking and no standard async framework on the toolchain here, so a service starts from a library choice. On 2026-10-19 the research checked both: `#include <net>` failed on libstdc++ 16 with "fatal error: net: No such file", and g++ 16.2.1 `-std=c++26` rejected `std::execution::just`, `then` and `std::this_thread::sync_wait` as "not a member". The default is standalone Asio 1.38.2 with coroutines. This document gives that decision, the shutdown, timeout, backpressure and TLS rules, and then the logging, text, time, filesystem, regex and container hazards that service code meets.

## No `std::net` and no `std::execution`

Do not write code against either. `std::net` (the Networking TS) is not in C++26. `std::execution` (P2300 senders and receivers) was voted into C++26, but cppreference lists no GCC, Clang or MSVC version for it (fetched 2026-10-19). `std::hive` is also missing (`#include <hive>` fails). `std::inplace_vector` is in GCC 16.

Both blocks below fail the compiler layer, which is the point. The harness checks that only the compiler layer fails.

```cpp
// bad-gate gate=compiler slug=std_net_bad
#include <net>

auto main() -> int {
    return 0;
}
```

```cpp
// bad-gate gate=compiler slug=std_execution_bad std=26
#include <execution>

auto main() -> int {
    auto sender = std::execution::just(1);
    static_cast<void>(sender);
    return 0;
}
```

For senders, use Asio coroutines. NVIDIA's `stdexec` is the reference implementation of senders, and it is an extra dependency. Its version and CMake name are UNVERIFIED here.

## The default stack

| Job | Default | Use the alternative when | Version (2026-10-19) | License | Floor |
| --- | --- | --- | --- | --- | --- |
| Async networking | standalone Asio | Boost.Asio if Boost is already a dependency. libuv if you must have a C event loop | Asio 1.38.2, Boost 1.92.0, libuv 1.53.0 | BSL-1.0, BSL-1.0, MIT | C++11, C++17 recommended |
| HTTP server and client | Boost.Beast over Asio | cpp-httplib for small blocking tools. Drogon for a full framework | Beast in Boost 1.92.0, cpp-httplib 0.62.0, Drogon 1.9.14 | BSL-1.0, MIT, MIT | C++11 (Beast), C++11 (httplib, unverified), C++17 (Drogon) |
| RPC | gRPC C++ | none | 1.84.0 | Apache-2.0 | C++17 |
| TLS | OpenSSL 3.x | mbedTLS on embedded targets | OpenSSL 4.0.3 latest tag (3.6.4 installed here), mbedTLS 4.2.0 | Apache-2.0 | C |
| Tracing | OpenTelemetry C++ | none | 1.29.0 | Apache-2.0 | C++14 or later, unverified |

More from the research. Crow 1.3.4 (target `Crow::Crow`) depends on Asio. oat++ 1.3.1 had its last release on 2024-12-01, a weak signal. gRPC C++ needs C++17 and a matching abseil build, and its `BUILDING.md` says every build must use the same C++ standard. libuv is a C event loop with no C++ coroutine story, so choose it only when embedding in something that already uses it. folly and proxygen publish weekly tags (folly `v2026.10.12.00`) with no stability promise, so do not make them a default. The licenses for Drogon, Crow, gRPC and mbedTLS are from memory in the research, and so are unverified.

Asio has no CMake package and its repository has no root `CMakeLists.txt`. Create an interface target. The research confirmed the missing root file and did not compile this snippet, so it is UNVERIFIED as a build.

```cmake
include(FetchContent)
FetchContent_Declare(asio
  GIT_REPOSITORY https://github.com/chriskohlhoff/asio.git
  GIT_TAG asio-1-38-2
  GIT_SHALLOW TRUE
  SYSTEM)
FetchContent_MakeAvailable(asio)
add_library(asio INTERFACE)
target_include_directories(asio SYSTEM INTERFACE ${asio_SOURCE_DIR}/asio/include)
target_compile_definitions(asio INTERFACE ASIO_STANDALONE)
find_package(Threads REQUIRED)
target_link_libraries(asio INTERFACE Threads::Threads)
```

With Boost 1.92.0, use the release archive, because the git tag needs submodules: `find_package(Boost 1.92 CONFIG REQUIRED COMPONENTS headers)`, and `Boost::headers` carries Asio and Beast. Do not mix Boost.Asio and standalone Asio headers in one target. cpp-httplib v0.62.0 is `FetchContent` tag `v0.62.0` with the target `httplib::httplib`. Its TLS comes from the `OpenSSL`, `wolfssl` or `MbedTLS` components.

## Shutdown, timeouts and backpressure

These are design rules from the Asio, Beast and gRPC documentation. The research did not compile them, so the Asio code below is a sketch of the documented API and is **UNVERIFIED** as code.

1. **One owner stops the loop.** Own the `io_context` (or a `thread_pool`) in one object. Close acceptors and cancel timers, and `run()` returns. Never call `std::exit` in a handler. [cpp-cli.md](cpp-cli.md) shows what `std::exit` skips.
2. **Every async operation has a timeout.** Race the operation against an `asio::steady_timer` with `asio::experimental::awaitable_operators` (`||`), or use a cancellation slot.
3. **Cancellation is structured.** Use `asio::cancellation_signal` or `std::stop_token`. A coroutine started with `co_spawn(..., detached)` has no owner, and nobody sees its exception. Prefer `co_spawn(executor, task(), use_future)` or a scope object you join. [cpp-concurrency.md](cpp-concurrency.md) covers `std::jthread` and stop tokens, which the research ran.
4. **Every queue is bounded.** A bounded channel or a `max_connections` counter gives backpressure. An unbounded `std::queue` of pending writes is the common memory leak. Beast allows one outstanding write per stream.
5. **A socket is never shared between threads without a strand.**

The timeout pattern, as the library documents it:

```cpp
// illustrative slug=asio_timeout_sketch std=20
#include <asio/awaitable.hpp>
#include <asio/co_spawn.hpp>
#include <asio/experimental/awaitable_operators.hpp>
#include <asio/steady_timer.hpp>
#include <asio/this_coro.hpp>
#include <asio/use_awaitable.hpp>
#include <chrono>
#include <stdexcept>
#include <utility>

using asio::experimental::awaitable_operators::operator||;

auto with_timeout(asio::awaitable<void> operation, std::chrono::seconds limit)
    -> asio::awaitable<void> {
    asio::steady_timer timer(co_await asio::this_coro::executor, limit);
    auto outcome = co_await (std::move(operation) || timer.async_wait(asio::use_awaitable));
    if (outcome.index() == 1) {
        throw std::runtime_error("operation timed out");
    }
}
```

The bounded queue below needs only the standard library. A full queue refuses the new item and the caller decides: reject the request, wait, or shed load. The harness runs it.

```cpp
// good slug=bounded_queue_good
#include <cstddef>
#include <deque>
#include <mutex>
#include <optional>

namespace {

template <typename T> class BoundedQueue {
public:
    explicit BoundedQueue(std::size_t capacity) : capacity_(capacity) {}

    auto try_push(T value) -> bool {
        const std::scoped_lock lock{mutex_};
        if (items_.size() >= capacity_) {
            return false;
        }
        items_.push_back(std::move(value));
        return true;
    }

    auto try_pop() -> std::optional<T> {
        const std::scoped_lock lock{mutex_};
        if (items_.empty()) {
            return std::nullopt;
        }
        T value = std::move(items_.front());
        items_.pop_front();
        return value;
    }

private:
    std::mutex mutex_;
    std::deque<T> items_;
    std::size_t capacity_;
};

} // namespace

auto main() -> int {
    BoundedQueue<int> queue{2};
    const bool first = queue.try_push(1);
    const bool second = queue.try_push(2);
    const bool third = queue.try_push(3);
    return first && second && !third && queue.try_pop() == 1 ? 0 : 1;
}
```

## Tracing

Use OpenTelemetry C++ 1.29.0 for traces. Set the active span with a `Scope` object, and carry it across each `co_await` yourself: thread-local context does not follow a coroutine to another thread. This is the C++ counterpart of holding a span guard across `.await` in Rust. The research marks it **UNVERIFIED** for 1.29.0 specifics. The hazard follows from how the context storage is thread-local, and no code was run.

## TLS

Use OpenSSL 3.x. Set a minimum protocol version of TLS 1.2 or higher with `SSL_CTX_set_min_proto_version(ctx, TLS1_2_VERSION)`, verify the peer with `SSL_VERIFY_PEER`, and check the hostname. A model forgets the hostname check. A chain check without `SSL_set1_host` accepts any valid certificate for any host. Never disable verification to get a connection working. mbedTLS 4.2.0 (2026-07-07) is the choice for small footprints, and cpp-httplib supports it. Glaze 9.0.0 notes say its HTTP server and clients now refuse TLS 1.0 and 1.1.

OpenSSL 3.6.4 is installed here, so the sketch below is syntax-checked by the harness and not run. It follows OpenSSL's documented API and was not run by the research.

```cpp
// illustrative slug=openssl_client_sketch
#include <memory>
#include <openssl/ssl.h>

struct SslDeleter {
    void operator()(SSL_CTX* context) const { SSL_CTX_free(context); }
    void operator()(SSL* session) const { SSL_free(session); }
};

auto make_session(const char* host) -> std::unique_ptr<SSL, SslDeleter> {
    std::unique_ptr<SSL_CTX, SslDeleter> context{SSL_CTX_new(TLS_client_method())};
    if (!context || SSL_CTX_set_min_proto_version(context.get(), TLS1_2_VERSION) != 1) {
        return nullptr;
    }
    SSL_CTX_set_verify(context.get(), SSL_VERIFY_PEER, nullptr);
    std::unique_ptr<SSL, SslDeleter> session{SSL_new(context.get())};
    // Without this call the certificate chain is checked but the host name is not.
    if (!session || SSL_set1_host(session.get(), host) != 1) {
        return nullptr;
    }
    return session;
}
```

## Logging and formatting

Use `std::println` and `std::format` by default, spdlog 1.17.0 for application logging, and Quill 13.1.0 where logging sits on a latency-sensitive path. Use {fmt} 12.2.0 when the standard library is too old or you need {fmt}-only features. The standard library state, from cppreference on 2026-10-19:

| Feature | GCC libstdc++ | Clang libc++ | MSVC STL |
| --- | --- | --- | --- |
| `std::format` | 13 | 17 (14 partial) | 19.29 |
| `std::print`, `std::println` | 14 | 18 | 19.37 |
| `std::stacktrace` | 14 | not listed | 19.34 |
| Calendar and time zones | 14 | 19 partial | 19.29 |

The research verified these with g++ 16.2.1 (`-std=c++20` and `-std=c++23`, fmt 12.2.0, spdlog 1.17.0). A wrong argument count in a literal format string is a compile error for both {fmt} and `std::format`, because both check the string at compile time. A non-constant format string is a compile error for `std::format`, but `fmt::format(fmt::runtime(s), ...)` compiles and throws `fmt::format_error` ("argument not found") at run time.

```cpp
// bad-gate gate=compiler slug=runtime_format_string_bad
#include <format>
#include <string>

auto main() -> int {
    const std::string pattern = "{}";
    const std::string text = std::format(pattern, 1);
    return text.empty() ? 1 : 0;
}
```

`std::println` of a `std::u8string` is also a compile-time error, a static assertion that `std::formatter` must be specialized (verified). Convert first.

```cpp
// bad-gate gate=compiler slug=println_u8string_bad std=23
#include <print>
#include <string>

auto main() -> int {
    const std::u8string text = u8"x";
    std::println("{}", text);
    return 0;
}
```

The runtime-string hazard stays when you switch to {fmt}. `fmt::runtime` with text the user controls throws, and the exception escapes unless something catches it. Never use it with untrusted text. The block uses fmt 12.2.0 in header-only mode.

```cpp
// illustrative slug=fmt_runtime_throws_sketch std=20
#define FMT_HEADER_ONLY
#include <fmt/format.h>

auto main() -> int {
    try {
        const auto text = fmt::format(fmt::runtime("{} {}"), 1);
        return text.empty() ? 1 : 2;
    } catch (const fmt::format_error&) {
        return 0;
    }
}
```

That block is `illustrative` because the repository's include-cleaner check cannot map the {fmt} headers to the names used. It was run once outside the harness with g++ 16.2.1 `-std=c++23` and fmt 12.2.0 as installed, and it threw `fmt::format_error` with the message "argument not found" (observation on 2026-10-19).

Logging choices, from the research:

| Library | Pick when | Cost to know |
| --- | --- | --- |
| spdlog | The default for applications. Sinks, rotating files, async mode | Synchronous by default: it formats and writes on the calling thread. Async mode has a bounded queue and an overflow policy, block or overrun. |
| Quill | Latency-sensitive paths | Formatting happens on a backend thread and the arguments are copied into a queue. Passing a `std::string_view` or `const char*` to a deferred call needs the library's copy rules. The exact rules for v13 are UNVERIFIED. |
| glog or abseil logging | The code base is already on the Google stack | Abseil logging needs `absl::InitializeLog()`. Until it runs, messages go to stderr with the warning "All log messages before absl::InitializeLog() is called are written to STDERR" (seen in the research from RE2 linking abseil). |
| Structured logging | Services | None of these is tracing. Use OpenTelemetry C++ logs and traces for structured output. spdlog accepts custom formatters, and a JSON one is possible but not a first-class feature. Quill's structured output is UNVERIFIED. |

Quill's target is `quill::quill` (an alias seen in its `CMakeLists.txt` at v13.1.0), with tag `v13.1.0`. It bundles its own fmt as `quill::fmtquill`. spdlog is compiled by default, with `SPDLOG_HEADER_ONLY` as the alternative.

```cmake
FetchContent_Declare(spdlog
  GIT_REPOSITORY https://github.com/gabime/spdlog.git
  GIT_TAG v1.17.0
  GIT_SHALLOW TRUE
  SYSTEM)
FetchContent_MakeAvailable(spdlog)
target_link_libraries(app PRIVATE spdlog::spdlog)
# or: find_package(spdlog CONFIG REQUIRED)
```

The research's list of logging mistakes: using `std::cout <<` and `printf` instead of `std::println`; logging from a signal handler or from a destructor that can throw; formatting a `std::filesystem::path` or `char8_t` string with `{}` without converting it first; and building the message by concatenation and then passing it as the format string. On that last one the research says spdlog treats a single argument as a format string with no arguments. A check on 2026-10-19 with spdlog 1.17.0 and fmt 12.2.0 (observation, not a research measurement) logged a runtime `std::string` holding `user said {} and {0}` verbatim, with no formatting and no error. So with that version the hazard is a literal that holds `{}`, which the compile-time check rejects. The research's wording is **UNVERIFIED** for variables. Pass user text as an argument anyway: `logger->info("{}", text)`.

## Strings, text and `char8_t`

`std::string` holds UTF-8 bytes by convention, and `size()` counts bytes. The research verified `std::u8string{u8"héllo"}.size() == 6`. Since C++20, `u8"..."` literals are `char8_t[]`, so `std::string s = u8"x";` stops compiling. `std::filesystem::path p = u8"café.txt"` compiles, and `p.string()` and `p.u8string()` work (verified).

Converting `std::u8string` to `std::string` is a copy of each element. The research used a `reinterpret_cast` of the data pointer, which the aliasing rules allow because `char` types may alias anything. A loop with `static_cast<char>` does the same work and needs no `// INVARIANT:` comment, as [cpp-interop.md](cpp-interop.md) explains. The harness runs this block.

```cpp
// good slug=u8string_to_string_good
#include <string>

namespace {

auto to_bytes(const std::u8string& text) -> std::string {
    std::string out;
    out.reserve(text.size());
    for (const char8_t unit : text) {
        out.push_back(static_cast<char>(unit));
    }
    return out;
}

} // namespace

auto main() -> int {
    const std::u8string accented = u8"héllo";
    return accented.size() == 6 && to_bytes(accented).size() == 6 ? 0 : 1;
}
```

For real text work, use ICU 78.3 (`ICU::uc` and `ICU::i18n` after `find_package(ICU COMPONENTS uc i18n)`) for normalization, collation, case mapping and grapheme breaks. Use utfcpp 4.2.1 (header-only, `utf8::is_valid`, `utf8::utf8to16`) to validate and transcode. Use simdutf 9.3.2 for bulk validation at speed. `std::text_encoding` is in libstdc++ 14 or later per cppreference and is not a transcoder.

A model gets these wrong: `std::toupper` or `std::tolower` per byte on UTF-8, `s.size()` as a character count, `s.substr(0, n)` cutting a code point, and `std::wstring`, which has a 4-byte `wchar_t` on Linux and a 2-byte one on Windows.

## Time

Calendar and time zone support (`std::chrono::zoned_time`, `current_zone`, `%Z`) is in libstdc++ 14, libc++ 19 as partial, and MSVC 19.29. The research verified, with g++ 16.2.1 and with clang++ 22.1.8 on libstdc++, that `std::chrono::zoned_time{"Europe/Berlin", system_clock::now()}` formatted with `{:%F %Z}` printed `2026-10-19 CEST`. A zone's local time at a DST edge throws `std::chrono::nonexistent_local_time` or `std::chrono::ambiguous_local_time`. Time zone data comes from the system tzdata under libstdc++, and a minimal container without it throws `std::runtime_error` for a named zone. The exact message is UNVERIFIED.

Use `std::chrono::steady_clock` for durations and timeouts and `system_clock` for wall time. A model mixes them, or stores `time_t` in 32 bits. The block below uses a fixed date. It needs system tzdata at run time and a C++20 time-zone library at compile time (libstdc++ 14 or later, libc++ 19 or later as partial, per the support state above). It is `illustrative`, so the harness checks its syntax and does not run it. The `2026-10-19 CEST` output above is the research's run.

```cpp
// illustrative slug=zoned_time_sketch
#include <chrono>
#include <exception>
#include <format>
#include <string>

auto main() -> int {
    try {
        const auto noon =
            std::chrono::sys_days{std::chrono::year{2026} / std::chrono::October / 19} +
            std::chrono::hours{12};
        const std::chrono::zoned_time local{"Europe/Berlin", noon};
        const std::string text = std::format("{:%F %Z}", local);
        return text == "2026-10-19 CEST" ? 0 : 1;
    } catch (const std::exception&) {
        return 2;
    }
}
```

## Filesystem

Most `std::filesystem` functions throw `filesystem_error` unless you pass an `std::error_code&`. Choose per call site, and a service loop wants the `error_code` form. `path::string()` on a platform with a non-UTF-8 native encoding mangles non-ASCII names, so use `u8string()` for logs and storage. `create_directories` returns false for an existing directory without an error, and `exists()` followed by a create is a race. `canonical` requires the path to exist and `weakly_canonical` does not. Neither is a security check against symlinks. The last three points follow the documented semantics and are UNVERIFIED as code in the research.

The classic path bug is `operator/` with an absolute right-hand side, which replaces the left side: `path("/srv") / "/etc"` is `/etc`. Joining untrusted input this way is a path traversal. The first block is a gate-clean mistake. The second checks the input before joining and runs.

```cpp
// bad-behavior slug=path_join_absolute_bad
#include <filesystem>
#include <string>

namespace {

auto resolve(const std::filesystem::path& root, const std::string& user) -> std::filesystem::path {
    return root / user;
}

} // namespace

auto main() -> int {
    const auto path = resolve("/srv/data", "/etc/passwd");
    return path.string().starts_with("/srv/data") ? 0 : 1;
}
```

```cpp
// good slug=path_join_checked_good
#include <filesystem>
#include <string>

namespace {

auto resolve(const std::filesystem::path& root, const std::string& user) -> std::filesystem::path {
    const std::filesystem::path relative{user};
    if (relative.is_absolute() || relative.has_root_name()) {
        return {};
    }
    std::filesystem::path joined = (root / relative).lexically_normal();
    const auto inside = joined.lexically_relative(root);
    if (inside.empty() || *inside.begin() == "..") {
        return {};
    }
    return joined;
}

} // namespace

auto main() -> int {
    const bool rejected_absolute = resolve("/srv/data", "/etc/passwd").empty();
    const bool rejected_parent = resolve("/srv/data", "../etc/passwd").empty();
    const bool accepted = resolve("/srv/data", "a/b.txt").string() == "/srv/data/a/b.txt";
    return rejected_absolute && rejected_parent && accepted ? 0 : 1;
}
```

Neither check defends against symlinks. That needs the filesystem to enforce it, for example by opening relative to a directory handle.

## Regex

Do not use `std::regex` on untrusted input. The research measured one run each with g++ 16.2.1, `-std=c++23 -O2`, for the pattern `(a+)+b` on 26 letters `a` followed by `c`:

```text
std::regex  "(a+)+b" on "aaaaaaaaaaaaaaaaaaaaaaaaaa" + "c"  -> match=false  3042 ms
RE2         same pattern and input                          -> match=false    72 us
```

libstdc++'s `std::regex` is a backtracking engine and takes exponential time on that pattern. RE2 runs in linear time. The old stack overflow on long input did not reproduce: `std::regex_match` of 20,000,000 characters `a` against `(a|b)*` returned true without crashing on libstdc++ 16, at `-O0` with an 8 MB stack and at `-O2`. So say that `std::regex` is slow and risky on untrusted input, not that it crashes. Other standard libraries are UNVERIFIED.

The block is gate-clean and wrong for untrusted input. The harness does not run it, because running it would take seconds and, for longer input, much more.

```cpp
// bad-behavior slug=regex_backtracking_bad
#include <regex>
#include <string>

namespace {

auto matches(const std::string& input) -> bool {
    static const std::regex pattern{"(a+)+b"};
    return std::regex_match(input, pattern);
}

} // namespace

auto main(int argc, char** /*argv*/) -> int {
    try {
        return argc > 5 && matches(std::string(26, 'a') + "c") ? 1 : 0;
    } catch (const std::regex_error&) {
        return 2;
    }
}
```

Alternatives, with the research's versions. RE2 (2025-11-05, abseil-based, BSD-3) is the choice for untrusted input. It reports a bad pattern through `re.ok()` and `re.error()` and logs to stderr (seen: `Error parsing '(unclosed': missing ): (unclosed`). It does not throw, so check `ok()` before every match. CTRE 3.11.0 is for compile-time patterns. It is header-only and needs C++20, and its snippet is UNVERIFIED. PCRE2 10.49 is for backreferences or lookaround only, with `pcre2_set_match_limit` set for untrusted input. This is also UNVERIFIED. RE2 and PCRE2 headers are installed here.

## Containers and algorithms

Start with `std::vector`, `std::array`, `std::span` and `std::string_view`, and change only when a profile says so. `std::unordered_map` allocates a node per element and has poor cache behavior. The replacements are `absl::flat_hash_map` (abseil 20260817.0, Apache-2.0, C++17) and `ankerl::unordered_dense::map` (5.3.2, MIT, target `unordered_dense::unordered_dense`). Both invalidate iterators and pointers to elements on rehash, which `std::unordered_map` does not. A model swaps the type and keeps a stored pointer.

`std::flat_map` is in GCC 15 or later, libc++ 20 or later and MSVC 19.51. Inserting invalidates iterators because it is vector-backed, so an insert inside an iteration loop is undefined behavior. The research's deliberate misuse was not caught by AddressSanitizer, because a tiny vector did not reallocate, so do not rely on sanitizers for it. `std::inplace_vector` (GCC 16 only) replaces a small vector of fixed capacity. For a growable one use `absl::InlinedVector` or `boost::container::small_vector`, both UNVERIFIED as snippets.

Ranges views are lazy, and a view over a temporary dangles. `std::views::filter` caches `begin()` and is not const-iterable. The research stated both from documentation and did not compile them. Mixing an abseil build at C++17 with user code at C++20 changes `absl::string_view`, per gRPC's `BUILDING.md`, so build everything at one standard. The research suggests `-DCMAKE_CXX_STANDARD=23` globally and `ABSL_PROPAGATE_CXX_STD`; the flag name is UNVERIFIED.

The map mistake is old: `operator[]` on a map inserts a default element when the key is missing. The block shows it and the lookup that does not insert. The harness runs it.

```cpp
// good slug=map_lookup_good
#include <map>
#include <string>

auto main() -> int {
    std::map<std::string, int> counts;
    const bool missing = !counts.contains("a");
    const int viewed = counts["a"];
    return missing && viewed == 0 && counts.size() == 1 && !counts.contains("b") ? 0 : 1;
}
```

Other container mistakes from the research: erasing inside a range-for, `std::map<K, V>` where a sorted `std::vector` would do, `std::vector<bool>`, keeping iterators across `push_back`, and `std::list` for speed. [cpp-antipatterns.md](cpp-antipatterns.md) has the invalidation traps as checked blocks.

## Mistakes a model makes with services

1. Blocks the event loop with synchronous file I/O, `std::this_thread::sleep_for`, or a mutex held across a `co_await`.
2. Captures `this` or a reference in a lambda that outlives the object. The fix is `shared_from_this`, which the Asio examples use.
3. Writes `co_spawn(..., detached)` and never observes its exception or its shutdown.
4. Sets no timeout or limit on request size, header count or read time.
5. Writes sender and receiver code against `std::execution`, which does not exist yet.
6. Disables certificate verification to get a connection working.
7. Uses `std::net`, or mixes Boost.Asio and standalone Asio in one target.

## When the project's rules differ

A project that already standardised on a networking library, logging stack, TLS library, regex engine or style guide wins. If it uses Boost.Asio, libuv, Drogon or gRPC, write the new code in that library, and do not add standalone Asio beside it. If it logs through glog or its own wrapper, use that and not spdlog. A project that bans exceptions or `<regex>`, or that targets a standard below C++23, decides which of the replacements above are possible. What stays fixed for code you write or change: give every async operation a timeout and every queue a bound, verify the TLS peer and its host name, never pass untrusted text as a format string or to `std::regex`, and give every suppression a reason as [cpp-antipatterns.md](cpp-antipatterns.md) requires. Report an existing pattern that breaks these, such as an unbounded queue or disabled verification, and leave it unless the task is to fix it. Never edit a project configuration to make a check pass.
