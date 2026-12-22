# A bad-gate tidy block that fails to compile

A compile error also fails tidy, so naming tidy here would pass for the wrong reason.

```cpp
// bad-gate gate=tidy slug=compile_error_not_tidy
inline int broken() {
    return missing_name;
}
```
