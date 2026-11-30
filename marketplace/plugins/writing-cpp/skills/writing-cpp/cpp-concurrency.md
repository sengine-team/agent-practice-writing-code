---
example_cpp_std: "23"
---

# C++ concurrency, atomics and coroutines

Nearly every concurrency defect in C++ compiles clean, so the sanitizer tier is mandatory and not optional. On 2026-10-19 four defects built without a warning under g++ 16.2.1 and clang++ 22.1.8 at `-std=c++23 -Wall -Wextra -Wpedantic`: a data race on a plain `int`, a lock-order inversion, a detached thread reading `this` after its object died, and a concurrent `shared_ptr` reassignment. clang-tidy with `bugprone-*`, `cppcoreguidelines-*`, `concurrency-*` and `clang-analyzer-*` flagged none of the two lifetime cases. ThreadSanitizer (TSan) caught all four. The racy program even printed the correct `200000` in one plain run, so a passing run proves nothing.

Rust turns most of these into compile errors with `Send` and `Sync`. C++ does not, so run every concurrent test under TSan, in CI, in a build of its own. A single passing run proves little: TSan sees only the code paths that executed.

## Pick a model

C++ has no async and sync split. Choose by model: threads and locks, atomics, futures and tasks, coroutines, parallel algorithms.

1. Give each piece of data one owner. Hand data between threads through a queue: a mutex plus condition variable, or a library channel. Do not turn a message-passing problem into a shared lock.
2. For genuinely shared mutable state, use `std::mutex` with `std::scoped_lock`. Keep the mutex next to the data it guards, in the same class, and lock the whole check-and-act.
3. For one flag or counter with no other data published through it, use `std::atomic<T>` with the default `memory_order_seq_cst`. Use `relaxed` for pure statistics counters only. Use `acquire` and `release` only for a publish and consume pair you can explain in one sentence, and only with a passing TSan run. Do not write `compare_exchange` loops or lock-free structures by hand in application code.
4. For threads, use `std::jthread`. Use `std::thread` only on a platform without `jthread`. It is C++20, and `__cpp_lib_jthread` is 201911 on both toolchains here.
5. Fire and forget does not exist in the standard library. A discarded `std::async` blocks, and a detached thread outlives its captures. Use a joined `jthread`, or a pool with an explicit `join` or stop.
6. For many I/O connections, use coroutines on an event loop such as Asio. For CPU-bound data parallelism, use parallel algorithms (they need TBB with libstdc++) or OpenMP. For a few different tasks, use threads plus a queue.
7. Run concurrent tests under TSan (`-fsanitize=thread`). Do not combine TSan with ASan in one build.

## The sanitizer tier

TSan works with both compilers here (`libtsan.so.2` for g++, clang's `libclang_rt.tsan`):

```bash
g++     -std=c++23 -g -O1 -fsanitize=thread race.cpp -pthread -o race_tsan
clang++ -std=c++23 -g -O1 -fsanitize=thread race.cpp -pthread -o race_tsan
```

Do not pipe the run when you want its exit code. A first look showed exit 141, which was `SIGPIPE` from piping to `head`. The clang build exited 66 on a report, and the doc-example harness sets `TSAN_OPTIONS=exitcode=66`. Never set `abort_on_error=1`.

What TSan caught on both compilers:

| Defect | TSan report |
| --- | --- |
| Data race on a plain `int` | `WARNING: ThreadSanitizer: data race`, with both stacks and the thread creation sites |
| Lock-order inversion, one thread locks a then b and another locks b then a, run one after the other so nothing hangs | `lock-order-inversion (potential deadlock)` |
| A detached thread reading a `this` member after the object died | `data race` in the lambda |
| One `shared_ptr` object assigned while another thread reads it | `data race` |

TSan was silent on the fixed versions: an `std::atomic<int>` with two `jthread`s, `std::scoped_lock` taking two mutexes in opposite orders, and `std::atomic<std::shared_ptr<T>>`.

TSan does not catch a race that does not run in the test, a wrong memory order on hardware stronger than the model (x86 hides many), false sharing (it is a speed problem only), blocking in the wrong place, a deadlock on a path the test did not take, or a lifetime bug that is not also a race.

ASan caught the reference-capture dangling stack value: `AddressSanitizer: stack-use-after-return` on clang++ 22.1.8 with `-fsanitize=address -fsanitize-address-use-after-return=always`. Name that flag explicitly, because without it ASan's use-after-return detection is off by default on g++ and older settings. The tier is one build with `-fsanitize=address,undefined` and one with `-fsanitize=thread`.

The three blocks below are real TSan runs. Each one fails the whole sanitizer run with exit code 66 and passes the compiler and the gate. The first race is on a plain `int`, the second is the lock-order inversion, and the third reassigns one `shared_ptr` object while another thread reads it.

```cpp
// bad-behavior sanitizer=tsan slug=data_race_bad
#include <thread>

auto main() -> int {
    int counter = 0;
    std::thread first([&counter] {
        for (int i = 0; i < 100000; ++i) {
            ++counter;
        }
    });
    std::thread second([&counter] {
        for (int i = 0; i < 100000; ++i) {
            ++counter;
        }
    });
    first.join();
    second.join();
    return counter == 200000 ? 0 : 1;
}
```

```cpp
// bad-behavior sanitizer=tsan slug=lock_order_bad
#include <mutex>
#include <thread>

auto main() -> int {
    std::mutex first;
    std::mutex second;
    std::thread forward([&] {
        const std::unique_lock outer(first);
        const std::unique_lock inner(second);
    });
    forward.join();
    std::thread backward([&] {
        const std::unique_lock outer(second);
        const std::unique_lock inner(first);
    });
    backward.join();
    return 0;
}
```

```cpp
// bad-behavior sanitizer=tsan slug=shared_ptr_race_bad
#include <memory>
#include <thread>

auto main() -> int {
    auto current = std::make_shared<int>(1);
    int seen = 0;
    {
        const std::jthread writer([&current] { current = std::make_shared<int>(2); });
        const std::jthread reader([&current, &seen] { seen = *current; });
    }
    return seen == 1 || seen == 2 ? 0 : 1;
}
```

The fixed form of the first is an atomic with two `jthread`s. It printed `200000` and TSan was silent:

```cpp
// good slug=atomic_counter_good
#include <atomic>
#include <thread>

auto main() -> int {
    std::atomic<int> counter{0};
    {
        const std::jthread first([&counter] {
            for (int i = 0; i < 100000; ++i) {
                counter.fetch_add(1, std::memory_order_relaxed);
            }
        });
        const std::jthread second([&counter] {
            for (int i = 0; i < 100000; ++i) {
                counter.fetch_add(1, std::memory_order_relaxed);
            }
        });
    }
    return counter.load() == 200000 ? 0 : 1;
}
```

## Threads and jthread

`std::jthread` joins in its destructor and passes a `std::stop_token` to the callable when its first parameter takes one. Cancellation is cooperative: the loop must poll `stop_requested()`, or wait with `std::condition_variable_any::wait(lock, stop_token, predicate)`.

| Case | Result |
| --- | --- |
| `std::jthread` with a `stop_token` loop | On scope exit the destructor requested stop and joined. The program printed `worker stopped cleanly after loop`, exit 0 |
| An exception through `std::async` | `future.get()` rethrows in the caller (`got: boom`) |
| `std::async(std::launch::async, f)` with the result discarded | The temporary future's destructor joined: `blocked 500 ms`. The call is synchronous |
| `std::async(f)` with the default policy | Ran on another thread here, but the standard lets it defer. Name the policy |
| `std::thread` destroyed while joinable | `std::terminate`. No compiler or clang-tidy warning. The runtime result is **UNVERIFIED** here, because the research withdrew every run that ends in `std::terminate` |
| An exception escaping a thread function | `std::terminate`. **UNVERIFIED** at runtime for the same reason |

```cpp
// good slug=jthread_stop_good
#include <atomic>
#include <stop_token>
#include <thread>

auto main() -> int {
    std::atomic<int> ticks{0};
    {
        const std::jthread worker([&ticks](const std::stop_token& token) {
            while (!token.stop_requested()) {
                ticks.fetch_add(1, std::memory_order_relaxed);
                std::this_thread::yield();
            }
        });
        while (ticks.load() == 0) {
            std::this_thread::yield();
        }
    }
    return ticks.load() > 0 ? 0 : 1;
}
```

`std::async` is `[[nodiscard]]` in libstdc++ 16, so a discarded result warns. The research saw only g++ warn (`-Wunused-result`). When this document's block was compiled, clang++ 22.1.8 warned too, and `bugprone-unused-return-value` flagged it. Both compilers fail the block under `-Werror`.

```cpp
// bad-gate gate=compiler slug=async_discarded_bad
#include <future>

namespace {

void work() {}

} // namespace

auto main() -> int {
    std::async(std::launch::async, work);
    return 0;
}
```

A `std::thread` member without a join in the destructor ends in `std::terminate`. Use `std::jthread`. The block is marked `bad-behavior` with no sanitizer, so the harness checks that it passes the whole gate (format, both compilers with warnings as errors, clang-tidy) and never runs it. Its run result is **UNVERIFIED**.

```cpp
// bad-behavior slug=thread_member_bad
#include <thread>

namespace {

class Worker {
public:
    Worker() : thread_([] {}) {}

private:
    std::thread thread_;
};

} // namespace

auto main() -> int {
    const Worker worker;
    static_cast<void>(worker);
    return 0;
}
```

## Mutexes and lock objects

- `std::scoped_lock lock(a, b)` locks several mutexes without deadlock. Two threads taking `(a, b)` and `(b, a)` ran clean under TSan on both compilers, exit 0. Two `std::lock_guard`s in opposite order are the lock-order inversion above.
- Keep the mutex with the data it guards, and lock the whole check-and-act.
- `std::mutex` is not recursive. Locking it twice from one thread is undefined behavior and usually a hang. Redesign instead of reaching for `std::recursive_mutex`.
- Use `std::unique_lock` only when you must unlock early or hand the lock to a condition variable.
- Do not hold a lock across a call to unknown code, or across a `co_await`.

```cpp
// good slug=scoped_lock_good
#include <mutex>
#include <thread>

namespace {

struct Account {
    std::mutex mutex;
    int balance = 100;
};

void transfer(Account& from, Account& to, int amount) {
    const std::scoped_lock lock(from.mutex, to.mutex);
    from.balance -= amount;
    to.balance += amount;
}

} // namespace

auto main() -> int {
    Account first;
    Account second;
    {
        const std::jthread forward([&] { transfer(first, second, 10); });
        const std::jthread backward([&] { transfer(second, first, 5); });
    }
    return first.balance + second.balance == 200 ? 0 : 1;
}
```

An unnamed lock locks nothing. `std::lock_guard<std::mutex>(m);` is a vexing-parse declaration and does not compile. Both compilers warn with `-Wvexing-parse` or `-Wparentheses`. `std::lock_guard<std::mutex>{m};` compiles and locks for no following line, because the temporary dies at the semicolon. Both compilers warn (`-Wunused-value` on clang++, `-Wunused-result` on g++, because the constructor is `[[nodiscard]]`), and `bugprone-unused-raii` fires with "object destroyed immediately after creation".

```cpp
// bad-gate gate=compiler slug=unnamed_lock_bad
#include <mutex>

auto main() -> int {
    std::mutex mutex;
    int value = 0;
    std::lock_guard<std::mutex>{mutex};
    value = 1;
    return value == 1 ? 0 : 1;
}
```

## Condition variables

Always wait with a predicate: `cv.wait(lock, pred)`. Set the predicate's variables while holding the mutex, then notify. A bare `cv.wait(lock)`, with or without an `if`, misses a wakeup that happened before the wait and takes a spurious wakeup as real.

Do not trust the tool for this. In the research, `bugprone-spuriously-wake-up-functions` produced no warning on `cv.wait(lk)`, on `if (!ready) cv.wait(lk)` or on `wait_for(lk, 1s)` on clang-tidy 22.1.8 with libstdc++ 16 at `-std=c++23`. The check is listed and did not fire, and why is **UNVERIFIED**. The review rule is: every condition-variable wait takes a predicate.

```cpp
// good slug=condition_variable_good
#include <condition_variable>
#include <mutex>
#include <thread>

auto main() -> int {
    std::mutex mutex;
    std::condition_variable ready_changed;
    bool ready = false;
    int value = 0;
    int seen = 0;
    {
        const std::jthread consumer([&] {
            std::unique_lock lock(mutex);
            ready_changed.wait(lock, [&] { return ready; });
            seen = value;
        });
        {
            const std::scoped_lock lock(mutex);
            value = 42;
            ready = true;
        }
        ready_changed.notify_one();
    }
    return seen == 42 ? 0 : 1;
}
```

The bare wait passes the whole gate. The block below is marked `bad-behavior` with no sanitizer, so the harness checks that it passes format, both compilers and clang-tidy, and never runs it:

```cpp
// bad-behavior slug=cv_bare_wait
#include <condition_variable>
#include <mutex>
#include <thread>

auto main() -> int {
    std::mutex mutex;
    std::condition_variable ready_changed;
    bool ready = false;
    const std::jthread producer([&] {
        {
            const std::scoped_lock lock(mutex);
            ready = true;
        }
        ready_changed.notify_one();
    });
    std::unique_lock lock(mutex);
    if (!ready) {
        ready_changed.wait(lock);
    }
    return 0;
}
```

## Atomics and memory order

The default `seq_cst` is correct and nearly always fast enough. A model reaches for `relaxed`, `acquire` and `release` too early.

- `relaxed` fits an independent counter or statistic that nothing else reads after it.
- `acquire` and `release` fit a flag that publishes other data. The writer stores the data, then `store(release)`. The reader does `load(acquire)`, then reads the data.
- The research could not produce a reliable demonstration of a wrong memory order on this x86 machine, because x86 gives release and acquire for free. TSan models the C++ memory model and may report a race for a relaxed flag that publishes data, but that was not tested. Treat every claim about a wrong order as **UNVERIFIED** here, and do not trust a green x86 run.
- Use `std::atomic<bool>` or `std::stop_token` for a cross-thread flag, never `volatile` or a plain `bool`.

A plain `std::shared_ptr` written by one thread and read by another is a data race on both compilers. Copies of different `shared_ptr` objects that share one control block are safe, but reading and writing the same `shared_ptr` object is not. `std::atomic<std::shared_ptr<T>>` (C++20) with `store` and `load` from two `jthread`s left TSan silent on both compilers with libstdc++ 16.

```cpp
// good slug=atomic_shared_ptr_good
#include <atomic>
#include <memory>
#include <thread>

namespace {

struct Config {
    int version;
};

} // namespace

auto main() -> int {
    std::atomic<std::shared_ptr<const Config>> current{std::make_shared<const Config>(Config{1})};
    int seen = 0;
    {
        const std::jthread writer(
            [&current] { current.store(std::make_shared<const Config>(Config{2})); });
        const std::jthread reader([&current, &seen] { seen = current.load()->version; });
    }
    return seen == 1 || seen == 2 ? 0 : 1;
}
```

Mutating the pointee from two threads is a race even when each thread holds its own copy. The research stated this rule but did not run it, so it is **UNVERIFIED** here. The next block passes the whole gate and is marked `bad-behavior` with no sanitizer, so the harness checks the gate and never runs it. It has no `sanitizer=` marker because a TSan run of it exited 66 in only some runs, probably because the atomic reference-count operations on the shared control block order the two threads and can hide the race.

```cpp
// bad-behavior slug=shared_ptr_pointee_bad
#include <memory>
#include <thread>

auto main() -> int {
    const auto shared = std::make_shared<int>(0);
    {
        const std::jthread first([shared] {
            for (int i = 0; i < 100000; ++i) {
                ++*shared;
            }
        });
        const std::jthread second([shared] {
            for (int i = 0; i < 100000; ++i) {
                ++*shared;
            }
        });
    }
    return *shared == 200000 ? 0 : 1;
}
```

## False sharing

Two threads each doing 20 million relaxed `fetch_add` calls on adjacent atomics took 348 ms. With each counter on its own cache line (`alignas(64)`) it took 68 ms, about 5 times faster (g++ `-O2`, `line=64`). Use `alignas(std::hardware_destructive_interference_size)`. It compiled clean on g++ 16 with `-Wall -Wextra`. GCC can warn with `-Winterference-size` when the constant is used in a header, which did not appear here. The block below shows the layout; the timing is the research's, not the harness's.

```cpp
// good slug=false_sharing_good
#include <atomic>
#include <new>
#include <thread>

namespace {

struct alignas(std::hardware_destructive_interference_size) PaddedCounter {
    std::atomic<int> value{0};
};

} // namespace

auto main() -> int {
    PaddedCounter counters[2];
    {
        const std::jthread first(
            [&] { counters[0].value.fetch_add(1, std::memory_order_relaxed); });
        const std::jthread second(
            [&] { counters[1].value.fetch_add(1, std::memory_order_relaxed); });
    }
    return counters[0].value.load() + counters[1].value.load() == 2 ? 0 : 1;
}
```

## Coroutines and std::generator

As of 2026-10-19, language coroutines are stable in GCC and Clang. `std::generator` (C++23) compiled and ran on g++ 16.2.1 and clang++ 22.1.8 with `-std=c++23` and printed `0 1 1 2 3 5 8 13 21 34` for a Fibonacci generator. `__cpp_lib_generator` is 202207L. The block below is illustrative because g++ 16.2.1 with the strict warning set reports `-Wnull-dereference` inside the `<generator>` header at `-O1`, which fails the harness under `-Werror`. clang++ accepts it.

```cpp
// illustrative slug=generator_good
#include <generator>

namespace {

auto fibonacci(int count) -> std::generator<int> {
    int first = 0;
    int second = 1;
    for (int i = 0; i < count; ++i) {
        co_yield first;
        const int next = first + second;
        first = second;
        second = next;
    }
}

} // namespace

auto main() -> int {
    int sum = 0;
    for (const int value : fibonacci(10)) {
        sum += value;
    }
    return sum == 88 ? 0 : 1;
}
```

C++26 was approved in March 2026 and includes `std::execution` (P2300 senders and receivers). It is **not available** in the installed libstdc++ 16: `#include <execution>` succeeds, but `__cpp_lib_senders` is not defined, and the header only provides the parallel-algorithm policies. There is no `<stdexec>` header. NVIDIA's stdexec is the reference implementation and is described as experimental. libc++ status is **UNVERIFIED**. Do not assume senders and receivers because C++26 is "done".

Library choice: use Asio's `awaitable` for network and I/O code (Boost 1.91.0, with Boost.Cobalt since 1.84 layering coroutine primitives on Asio), `std::generator` for lazy sequences, and do not write your own `promise_type` task in product code unless you must. cppcoro and libunifex maintenance in 2026 is **UNVERIFIED**. Do not recommend cppcoro for new code.

### Lifetime pitfalls in coroutines

A coroutine frame stores its parameters by value, but a reference parameter stores the reference and not the object. In the research test, a coroutine took `const std::string&`, suspended, the caller returned, and the coroutine resumed. Both compilers were silent. The tidy check `cppcoreguidelines-avoid-reference-coroutine-parameters` flagged it: `coroutine parameters should not be references`. The run without a sanitizer printed garbage, but that is undefined behavior and the research withdrew it as **UNVERIFIED**. With clang's `-fsanitize=address` it reported `stack-use-after-return` in the resumed coroutine. Take parameters by value or by `shared_ptr`. Pass a `string_view` only if the viewed data outlives the whole coroutine.

```cpp
// bad-gate gate=tidy slug=coro_ref_param_bad
#include <coroutine>
#include <cstddef>
#include <string>

namespace {

struct Task {
    struct promise_type {
        auto get_return_object() -> Task { return {}; }
        auto initial_suspend() -> std::suspend_never { return {}; }
        auto final_suspend() noexcept -> std::suspend_never { return {}; }
        void return_void() {}
        void unhandled_exception() {}
    };
};

auto length_later(const std::string& text) -> Task {
    co_await std::suspend_always{};
    const std::size_t size = text.size();
    static_cast<void>(size);
}

} // namespace

auto main() -> int {
    static_cast<void>(length_later("abc"));
    return 0;
}
```

`cppcoreguidelines-avoid-capturing-lambda-coroutines` fires on `[&name]() -> T { co_await ...; }` with "coroutine lambda may cause use-after-free", because the lambda object can die while the coroutine still uses its captures. Pass the value as a parameter instead of capturing it, or make the lambda outlive the coroutine.

```cpp
// bad-gate gate=tidy slug=coro_lambda_bad
#include <coroutine>
#include <string>

namespace {

struct Task {
    struct promise_type {
        auto get_return_object() -> Task { return {}; }
        auto initial_suspend() -> std::suspend_never { return {}; }
        auto final_suspend() noexcept -> std::suspend_never { return {}; }
        void return_void() {}
        void unhandled_exception() {}
    };
};

} // namespace

auto main() -> int {
    const std::string name = "abc";
    auto task = [&name]() -> Task {
        co_await std::suspend_always{};
        static_cast<void>(name.size());
    };
    static_cast<void>(task());
    return 0;
}
```

`misc-coroutine-hostile-raii` fires on a `std::scoped_lock` or `std::lock_guard` alive across a `co_await`. A mutex held across a suspension may be resumed on another thread, which is undefined for `std::mutex`, or may deadlock. `cppcoreguidelines-no-suspend-with-lock` did not fire on the same code where the `misc-` check did, so enable both.

```cpp
// bad-gate gate=tidy slug=coro_lock_bad
#include <coroutine>
#include <mutex>

namespace {

struct Task {
    struct promise_type {
        auto get_return_object() -> Task { return {}; }
        auto initial_suspend() -> std::suspend_never { return {}; }
        auto final_suspend() noexcept -> std::suspend_never { return {}; }
        void return_void() {}
        void unhandled_exception() {}
    };
};

auto guarded(std::mutex* mutex) -> Task {
    const std::scoped_lock lock(*mutex);
    co_await std::suspend_always{};
}

} // namespace

auto main() -> int {
    std::mutex mutex;
    static_cast<void>(guarded(&mutex));
    return 0;
}
```

Not run by the research, so review these by hand: awaiting from a detached task, executor and thread-affinity bugs, exceptions out of `unhandled_exception`, `co_await` in a destructor, and a dangling `string_view` held by a `generator`.

## Parallel algorithms, OpenMP and task systems

`std::reduce(std::execution::par, ...)` with libstdc++ compiles but fails at link time without TBB: `undefined reference to tbb::detail::r1::initialize(...)`. With `-ltbb` (oneTBB 2023.1.0-1 here) it linked and ran with exit 0. Clang with libstdc++ has the same requirement. libc++'s parallel algorithm support is incomplete (**UNVERIFIED**). In CMake:

```cmake
find_package(TBB REQUIRED)
target_link_libraries(app PRIVATE TBB::tbb)
```

The standard says an exception thrown from a callable in a parallel algorithm calls `std::terminate`; the research did not run it. A predicate or operation must not touch shared state without synchronization, and `par_unseq` additionally forbids locks.

OpenMP was not tested: `-fopenmp` on g++, and clang needs `libomp` (whether it is installed here is **UNVERIFIED**). TSan with OpenMP can report false positives unless the runtime is TSan-aware, which is from memory and **UNVERIFIED**.

For task systems, TBB `task_group`, Taskflow or a hand-written pool all work. The safe pool skeleton is a queue guarded by a mutex and a condition variable, workers as `jthread` members declared after the queue, and stop through `stop_token`. The research did not build that example.

`std::latch`, `std::barrier` and `std::counting_semaphore` (C++20, `<latch>`, `<barrier>`, `<semaphore>`) are available. Use them instead of a hand-rolled mutex and condition variable countdown. They were not run. A `thread_local` object is constructed on first use in each thread and destroyed at thread exit, and no other thread should hold a reference to it.

## Ownership traps across threads

All of these compile clean on both compilers at `-std=c++23 -Wall -Wextra -Wpedantic`, and clang-tidy with the check groups above flagged neither dangling case.

1. `std::thread([&local]{ ... }).detach();` in a function that returns is a stack-use-after-return. ASan with `-fsanitize-address-use-after-return=always` caught it. TSan is not the right tool.
2. `std::thread([this]{ ... }).detach();` in a method, then the object destroyed: TSan reported the data race on the member. The fix is a `jthread` member declared last, so it is destroyed first, or capturing a `shared_ptr` through `enable_shared_from_this` and `shared_from_this()`.
3. Ban `detach()`. A task that must outlive its creator owns its data through move or copy captures, never through references or `this`.
4. A `[&]` capture in anything that runs later (`std::thread`, `std::async`, a queue of `std::function`) is the same defect.
5. A `shared_ptr` control block is atomic and the pointee is not. Copying a `shared_ptr` between threads is safe. Mutating the pointee, or reassigning the same `shared_ptr` object, is a race. Use `atomic<shared_ptr<T>>` or a mutex for the latter.
6. A `std::thread` member without a join in the destructor ends in `std::terminate`. Use `std::jthread`.

The detached `this` case below passes the whole gate. It is a `bad-behavior` block with no sanitizer, which the harness checks and never runs.

```cpp
// bad-behavior slug=detach_this_bad
#include <thread>

namespace {

class Worker {
public:
    void run() {
        std::thread([this] { ++value_; }).detach();
    }

private:
    int value_ = 0;
};

} // namespace

auto main() -> int {
    Worker worker;
    worker.run();
    return 0;
}
```

## What a model gets wrong by default

1. Uses `std::thread` and forgets `join`, or calls `detach()` with captured references or `this`.
2. Calls `std::async` and drops the future, or relies on the default launch policy.
3. Writes `cv.wait(lk)` without a predicate, or sets the flag outside the mutex.
4. Uses `volatile` or a plain `bool` as a cross-thread flag.
5. Locks two mutexes with two `lock_guard`s in inconsistent order, instead of one `scoped_lock`.
6. Reaches for `memory_order_relaxed`, `acquire` or `release` for speed without a measured need.
7. Believes `shared_ptr` makes the pointee thread-safe, or reassigns a shared `shared_ptr` concurrently.
8. Holds a mutex across a `co_await`, or uses reference parameters or capturing lambdas in coroutines.
9. Writes `std::execution::par` and does not link TBB.
10. Assumes `std::execution` senders and receivers exist because C++26 is approved.
11. Claims a concurrent test passes after one run. Races and lock-order bugs need TSan, and it sees only executed paths.
12. Forgets that TSan and ASan cannot share a build, and that `-fsanitize-address-use-after-return=always` is needed for stack lifetime bugs.
13. Ignores false sharing in per-thread counters (5 times slower in the measurement).
14. Lets an exception escape a thread entry point or a parallel-algorithm callable.

## What tools exist

The clang-tidy concurrency set is thin: `concurrency-mt-unsafe`, `concurrency-thread-canceltype-asynchronous` and a few `bugprone-` checks. `concurrency-mt-unsafe` flags every `getenv` and `strerror`, so the shipped baseline turns it off; enable it for services. The useful gate pieces are `misc-coroutine-hostile-raii`, `cppcoreguidelines-avoid-reference-coroutine-parameters`, `bugprone-unused-raii` and `performance-noexcept-move-constructor`. `-Wthread-safety` caught nothing in the corpus because the code had no annotations; use it only when the code carries thread-safety annotations. The corpus defect "manual lock with an early return" was caught by no tool. Only a scoped lock type or thread-safety annotations would catch it.

## When the project's rules differ

A project's own concurrency model, declared standard, sanitizer tier, `.clang-tidy`, `.clang-format` and exception policy replace the defaults here. Use `std::jthread`, `std::latch`, `std::barrier` and `atomic<shared_ptr>` only when the declared standard has them (C++20), and `std::generator` only at C++23. A project that uses `std::thread` with a join discipline, a thread pool library or OpenMP keeps it, and the TSan rule and the ownership traps still apply to code you write. If the project has no sanitizer tier, say so in your report and still name the TSan command for threaded code. An existing detached thread, `volatile` flag or bare `wait` is reported once and not copied into new code. If exceptions are forbidden, the thread-entry and callback rules become "return an error value". Never edit a project's `.clang-tidy`, flags or presets to make a check pass.
