# A bad-gate block that fails a layer other than the one named

```cpp
// bad-gate gate=compiler slug=fails_tidy_only
//~ #include <string>
//~ #include <utility>
inline auto reuse() -> unsigned long {
    std::string first = "text";
    const std::string second = std::move(first);
    return first.size() + second.size();
}
```
