# A bad-gate format block that also fails tidy

```cpp
// bad-gate gate=format slug=format_and_tidy
//~ #include <string>
//~ #include <utility>
inline auto reuse() -> unsigned long {
  std::string first = "text";
  const std::string second = std::move(first);
  return first.size() + second.size();
}
```
