# A bad-behavior block that does not pass the gate

```cpp
// bad-behavior slug=fails_compiler
inline int broken() {
    return missing_name;
}
```
