---
example_python_version: "3.12"
---

# Marker harness fixture

This document exists to test the doc-example harness. It is not shipped to users.

A clean block that must pass both tools.

```python
# good
from __future__ import annotations


def double(value: int) -> int:
    return value * 2
```

A block the gate does catch, so it must fail.

```python
# bad-gate
from __future__ import annotations


def append_to(value: int, acc: list[int] = []) -> list[int]:
    acc.append(value)
    return acc
```

A block the gate does not catch, so it must pass.

```python
# bad-behavior
from __future__ import annotations


def total(values: list[int]) -> int:
    rows = (v for v in values)
    if not any(v > 0 for v in rows):
        return 0
    return sum(rows)
```

A block that is skipped entirely.

```python
# illustrative
type Alias[T] = list[T]
```
