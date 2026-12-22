# A bad-behavior block whose sanitizer run does not fail

The program is well behaved, so the run exits 0 and the claim is false.

```cpp
// bad-behavior sanitizer=asan slug=well_behaved
auto main() -> int {
    return 0;
}
```
