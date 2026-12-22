# A good block that trips tidy

```cpp
// good slug=use_after_move
//~ #include <string>
//~ #include <utility>
inline auto reuse() -> unsigned long {
    std::string first = "text";
    const std::string second = std::move(first);
    return first.size() + second.size();
}
```
