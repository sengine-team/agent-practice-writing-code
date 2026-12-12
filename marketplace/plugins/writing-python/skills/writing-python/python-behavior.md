# Python behavior — judgment depth (lazy)

Read only when SKILL.md **Behavior (judgment)** sends you here. Lazy by design — not loaded
with the skill. Mechanical cases below (swallowed exceptions, mutable defaults, import-time I/O,
high-arity positional knobs, I/O in properties) are now caught by `strict-config.toml` and
`check_python_ast.py`; this file keeps the rationale, good/bad pairs, and pure judgment habits.

## 1. No silent swallow

Never `except: pass` or bare `except` that drops the error. Re-raise, or log and choose a path
deliberately. Narrow the exception type when you catch.

Bad:
```python
def load_config(path: str) -> dict[str, str]:
    try:
        with open(path) as f:
            return parse(f.read())
    except Exception:
        pass  # silent swallow — caller never knows
    return {}
```

Good:
```python
import logging

_log = logging.getLogger(__name__)


def load_config(path: str) -> dict[str, str]:
    try:
        with open(path) as f:
            return parse(f.read())
    except OSError as exc:
        _log.warning("config missing at %s: %s", path, exc)
        return {}
    # unexpected errors still propagate
```

## 2. No import-time I/O or network

Module import must stay pure: no open files, no sockets, no env reads that can fail mid-import.
Do that work in a function, factory, or explicit startup.

Bad:
```python
# runs on every import — fails CI, slows tests, races
_CONFIG = json.loads(Path("/etc/app/config.json").read_text())
_SESSION = requests.Session()
_SESSION.get("https://example.com/health")
```

Good:
```python
from __future__ import annotations

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def load_config(path: Path | None = None) -> dict[str, str]:
    target = path or Path("/etc/app/config.json")
    return json.loads(target.read_text())
```

## 3. No mutable default args; use factories

Default `list`/`dict`/`set` is shared across calls. Use `None` and build inside, or a factory.

Bad:
```python
def append_item(item: str, bucket: list[str] = []) -> list[str]:
    bucket.append(item)
    return bucket  # same list for every default-call
```

Good:
```python
def append_item(item: str, bucket: list[str] | None = None) -> list[str]:
    out = bucket if bucket is not None else []
    out.append(item)
    return out
```

## 4. Closed string sets → `Literal` / `Enum`

When the set of values is fixed, type it closed. Callers and checkers then catch typos.

Bad:
```python
def set_level(level: str) -> None:
    if level not in ("debug", "info", "error"):
        raise ValueError(level)
    ...
```

Good:
```python
from typing import Literal

Level = Literal["debug", "info", "error"]


def set_level(level: Level) -> None:
    ...
```

Or an `Enum` when you need iteration, methods, or a stable public name.

## 5. High-arity option APIs → keyword-only after `*`

Once a function has several optional knobs, force names. Positional piles of bools and ints are
easy to swap.

Bad:
```python
def connect(host: str, port: int, timeout: float, tls: bool, retry: int) -> Connection:
    ...
# connect("db", 5432, 5.0, True, 3) — what is True?
```

Good:
```python
def connect(
    host: str,
    port: int,
    *,
    timeout: float = 5.0,
    tls: bool = True,
    retry: int = 3,
) -> Connection:
    ...
# connect("db", 5432, timeout=5.0, tls=True, retry=3)
```

## 6. Properties / dunders stay O(1); heavy work is a method

`@property`, `__len__`, `__bool__`, and friends should be cheap lookups. I/O, network, or full
scans belong on an explicit method so call sites see the cost.

Bad:
```python
class Report:
    @property
    def summary(self) -> str:
        return self._render_from_disk()  # hidden I/O on attribute access
```

Good:
```python
class Report:
    @property
    def title(self) -> str:
        return self._title  # O(1)

    def build_summary(self) -> str:
        return self._render_from_disk()  # caller knows it works
```

---

## Adjacent habits (not body bullets)

### LBYL vs EAFP

Prefer EAFP when the alternative is a race (file exists then open; key may vanish). Prefer LBYL
when the check is cheap, local, and not racy — e.g. `if x is None` before use. Catch the
narrowest exception you expect; do not blanket `except Exception` for control flow.

### pathlib over string paths

Prefer `pathlib.Path` for joins, suffixes, and existence checks. Pass `Path | str` only at
boundaries that still speak strings; convert early.

### `cast` + `assert` is still a lie if unchecked

`cast()` does not check at runtime. If you must trust a boundary, prefer a narrow + assert or a
real runtime check that the type system understands. See SKILL §3: narrow, don't cast.

### logging vs print

Library and service code uses `logging.getLogger(__name__)`. `print` is for CLI user output or
deliberate scripts, not default diagnostics.

### Resources: context managers

Open files, locks, and sessions with `with` / contextlib so cleanup is guaranteed. Do not leave
close-on-success paths that skip close on error.
