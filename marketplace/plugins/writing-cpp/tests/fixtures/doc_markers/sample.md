---
title: "Sample reference"
---

# Sample reference

A minimal document exercising the marker parser and the runner.

```cpp
// good slug=sum_program
//~ #include <numeric>
//~ #include <vector>
auto main() -> int {
    const std::vector<int> values{1, 2, 3};
    const int total = std::accumulate(values.begin(), values.end(), 0);
    return total == 6 ? 0 : 1;
}
```

```cpp
// good std=17 slug=small_program
//~ #include <string>
static auto greeting(const std::string& name) -> std::string {
    return "hello " + name;
}

auto main() -> int {
    return greeting("reader").empty() ? 1 : 0;
}
```

```cpp
// bad-gate gate=format slug=ugly_layout
namespace {
struct Pair {
    int   first;
  int second;
};
} // namespace
```

```cpp
// bad-gate gate=compiler slug=unused_parameter
inline int first(int value, int other) {
    return value;
}
```

```cpp
// bad-behavior sanitizer=asan slug=heap_overflow
//~ #include <cstddef>
//~ #include <vector>
auto main(int argc, char** /*argv*/) -> int {
    const std::vector<int> values(4, 1);
    return values[static_cast<std::size_t>(argc) + 3];
}
```

```cpp
// bad-behavior slug=compiles_cleanly
namespace {
struct Pair {
    int first;
    int second;
};
} // namespace
```

```cpp
// illustrative
Widget make_widget(Config config) {
    return Widget{config};
}
```

```cpp
// illustrative slug=hidden_and_escape
//~ #include <string>
//~~ not hidden: one tilde is removed
std::string label;
```
