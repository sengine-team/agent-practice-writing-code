# A bad-behavior sanitizer block with no main

There is nothing to run, so the claim cannot be checked and must not pass.

```cpp
// bad-behavior sanitizer=asan slug=no_entry_point
namespace {
struct Pair {
    int first;
    int second;
};
} // namespace
```
