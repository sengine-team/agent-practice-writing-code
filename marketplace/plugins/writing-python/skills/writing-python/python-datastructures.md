---
example_python_version: "3.12"
---

# Python data structure defects (lazy)

Nine container mistakes that pass ruff and basedpyright and still produce a slow or wrong
program. Open it when SKILL.md sends you here, or when a container choice is the thing under
review.

Every pair below states the defect, the fix, and a measured reason. Timings and memory figures come
from CPython 3.14.6. Tooling claims come from ruff 0.16.4 and basedpyright 1.39.10 running on
CPython 3.12.3.

## Build a string with a list and one join

Accumulate the pieces in a list and call `str.join` once. Never grow a string attribute with `+=`
in a loop.

CPython optimizes `buf += chunk` in place, but only when `buf` is a plain function local at a
reference count of one. An attribute never qualifies, so every `+=` copies the whole string. That
turns a linear loop into a quadratic one.

```python
# bad-behavior
from __future__ import annotations


class Report:
    def __init__(self) -> None:
        self.body: str = ""

    def add(self, chunk: str) -> None:
        self.body += chunk

    def render(self) -> str:
        return self.body
```

```python
# good
from __future__ import annotations


class Report:
    def __init__(self) -> None:
        self._parts: list[str] = []

    def add(self, chunk: str) -> None:
        self._parts.append(chunk)

    def render(self) -> str:
        return "".join(self._parts)
```

The gap widens with the chunk size, so a ratio means nothing on its own. At ten thousand appends the
attribute version measured 3.3 times slower for a one-character chunk, 59 times for ten characters,
and 817 times for a hundred. Always name the chunk size beside the number.

One changed word moves code between the two curves. Rename `buf` to `self.buf` and the loop changes
complexity class with no diagnostic from either tool. PEP 8 already says not to rely on the
optimization, and this is why.

## Test membership against a set, not a list

Convert to a set once when you test more than once. `x in list` scans; `x in set` hashes.

```python
# bad-behavior
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


def keep_allowed(names: Iterable[str], allowed: list[str]) -> list[str]:
    return [name for name in names if name in allowed]
```

```python
# good
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


def keep_allowed(names: Iterable[str], allowed: Iterable[str]) -> list[str]:
    permitted = set(allowed)
    return [name for name in names if name in permitted]
```

Measured at 1000 elements: a hit costs 4.72 microseconds in a list against 36.0 nanoseconds in a
set, and a miss costs 11.09 microseconds against 22.5 nanoseconds. A miss is the worst case for the
list, because it scans every element before answering.

The crossover is roughly two membership tests. Build the set whenever you test more than once, and
keep the list only when you test exactly once.

## Use a deque when you pop from the left

Use `collections.deque` instead of `list.pop(0)` or `list.insert(0, ...)`; it makes each end
constant time. Both of those list operations shift every remaining element and are linear, so a
loop that calls them is quadratic.

```python
# bad-behavior
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

_NO_CHILDREN: tuple[str, ...] = ()


def visit(roots: Sequence[str], children: Mapping[str, list[str]]) -> list[str]:
    pending = list(roots)
    seen: list[str] = []
    while pending:
        node = pending.pop(0)
        seen.append(node)
        pending.extend(children.get(node, _NO_CHILDREN))
    return seen
```

```python
# good
from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

_NO_CHILDREN: tuple[str, ...] = ()


def visit(roots: Iterable[str], children: Mapping[str, list[str]]) -> list[str]:
    pending = deque(roots)
    seen: list[str] = []
    while pending:
        node = pending.popleft()
        seen.append(node)
        pending.extend(children.get(node, _NO_CHILDREN))
    return seen
```

One measured exception is worth knowing. If you only need the result reversed, `append` followed by
a single `reverse()` beat `deque.appendleft` at 1000 operations, 15.4 microseconds against 20.5.
Reach for the deque when you consume from the left, not merely when you produce in reverse.

## Choose between dict.get and try/except by the miss rate

Both spellings below are correct. Pick by how often the key is missing, not by taste.

```python
# good
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping


def total_known(counts: Mapping[str, int], keys: Iterable[str]) -> int:
    total = 0
    for key in keys:
        total += counts.get(key, 0)
    return total
```

```python
# good
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping


def total_known(counts: Mapping[str, int], keys: Iterable[str]) -> int:
    total = 0
    for key in keys:
        try:
            count = counts[key]
        except KeyError:
            count = 0
        total += count
    return total
```

Measured over 1000 lookups, `try/except` costs 0.62 times as much as `.get` when every key hits, and
3.68 times as much when every key misses. Entering a `try` is nearly free since Python 3.11, but
raising and catching a `KeyError` is not. The break-even miss rate is roughly 10 to 15 percent.

So use `try/except` on a hot path where misses are rare, and `.get` everywhere else. Write the
handler so it assigns a default. `except KeyError: pass` fires `SIM105` and, worse, leaves the
variable unbound.

One floor caveat applies below Python 3.11. Ruff's `PERF203` flags a loop whose entire body is a
`try`/`except`, because the setup cost was real before the zero-cost exception change of 3.11. The
rule is silent at a 3.11 floor or higher, and it does not fire on either block above, since each
loop body carries a second statement.

## Never pass a live default to setdefault

`setdefault` takes an ordinary argument, so it builds the default on every call, whether or not the
key is missing. If building the default has a side effect, that is a correctness bug, not a slow
path.

```python
# bad-behavior
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

OPENED: list[str] = []


class Session:
    def __init__(self, name: str) -> None:
        self.name: str = name
        OPENED.append(name)


def warm(store: dict[str, Session], names: Iterable[str]) -> None:
    for name in names:
        store.setdefault(name, Session(name))
```

```python
# good
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

OPENED: list[str] = []


class Session:
    def __init__(self, name: str) -> None:
        self.name: str = name
        OPENED.append(name)


def warm(store: dict[str, Session], names: Iterable[str]) -> None:
    for name in names:
        if name not in store:
            store[name] = Session(name)
```

Call `warm` twice on the same names and the bad version opens every session again, discards the
duplicate, and leaves it in `OPENED`. Nothing reports it, because the return value it throws away is
the one already in the dict.

`setdefault` stays fine when the default is a literal such as `[]` or `0`. The rule is about
defaults that do work.

## Convert a defaultdict before it leaves the function

Reading a missing key from a `defaultdict` inserts it. That makes an apparently read-only function a
writer, and it changes `len()` and iteration order behind the caller's back.

```python
# bad-behavior
from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


def tally(words: Iterable[str]) -> defaultdict[str, int]:
    counts: defaultdict[str, int] = defaultdict(int)
    for word in words:
        counts[word] += 1
    return counts


def report(counts: defaultdict[str, int], wanted: Iterable[str]) -> list[str]:
    return [f"{name}={counts[name]}" for name in wanted]
```

```python
# good
from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping


def tally(words: Iterable[str]) -> dict[str, int]:
    counts: defaultdict[str, int] = defaultdict(int)
    for word in words:
        counts[word] += 1
    return dict(counts)


def report(counts: Mapping[str, int], wanted: Iterable[str]) -> list[str]:
    return [f"{name}={counts.get(name, 0)}" for name in wanted]
```

`report` looks like a formatter. In the bad version it adds a zero entry for every name it was asked
about, so a later `len(counts)` or `for key in counts` sees invented keys.

Keep the `defaultdict` inside the function that builds it, and hand back `dict(counts)`. Annotating
that parameter `Mapping` in the function that reads it is the second half of the fix, because it
removes the temptation to index blindly.

## Pick a record type from the measured table

Use a slotted class or `dataclass(slots=True)` when instance count is the constraint. Use a plain
dataclass otherwise, because readability usually beats 40 bytes.

Per-instance cost for a three-field record, measured at 100,000 live instances:

| Record type | Bytes per instance |
|---|---|
| class with `__slots__` | 56 |
| `dataclass(slots=True)` | 56 |
| `NamedTuple` | 80 |
| plain class | 96 |
| plain dataclass | 96 |
| `dict` | 184 |

Two pieces of folklore need correcting. The slots saving is 40 bytes here, not the much larger
figures quoted from before Python 3.11, which shrank the object header and the per-instance
dictionary.

Slots also buys no measurable attribute-read speedup on 3.11 and later, where the specializing
interpreter already caches the plain lookup.

The `dict` row is the one worth acting on. A `dict` per record stores the keys as well as the values
and costs more than three times a slotted instance.

## Expect dataclass(slots=True) to hand back a different class

`@dataclass(slots=True)` cannot add `__slots__` to an existing class, so it builds a replacement and
returns that. Every reference captured before the decorator ran now points at a class no instance
belongs to.

```python
# bad-behavior
from __future__ import annotations

from dataclasses import dataclass

REGISTRY: dict[str, type[object]] = {}


def register[T](cls: type[T]) -> type[T]:
    REGISTRY[cls.__name__] = cls
    return cls


@dataclass(slots=True)
@register
class Job:
    name: str


def is_registered(job: Job) -> bool:
    return isinstance(job, REGISTRY["Job"])
```

```python
# good
from __future__ import annotations

from dataclasses import dataclass

REGISTRY: dict[str, type[object]] = {}


def register[T](cls: type[T]) -> type[T]:
    REGISTRY[cls.__name__] = cls
    return cls


@register
@dataclass(slots=True)
class Job:
    name: str


def is_registered(job: Job) -> bool:
    return isinstance(job, REGISTRY["Job"])
```

`is_registered` returns `False` in the bad version and `True` in the good one. Decorators apply
bottom-up, so anything that captures the class has to run above `@dataclass`, not below it.

The same staleness reached zero-argument `super()` on Python 3.10 through 3.12. There, the
`__class__` cell still referred to the pre-decoration class, and `super()` raised `TypeError:
super(type, obj): obj must be an instance or subtype of type`. CPython 3.13 repaired the cell, and
3.13 and 3.14 run it correctly. Write `super(Job, self)` explicitly if your floor is 3.12 or lower.

`slots=True` also breaks `cached_property`, on every version through 3.14. The cache needs a
`__dict__` to write into, so the first access raises `TypeError: No '__dict__' attribute on ...
instance to cache ... property`. Use `functools.lru_cache` on a module-level function, or drop
`slots=True` for that class.

## Sort a set before its order becomes observable

Wrap the set in `sorted()` the moment its order reaches a filename, an identifier, a cache key, or a
serialized payload. Set iteration order is not stable across runs.

```python
# bad-behavior
from __future__ import annotations


def cache_key(tags: set[str]) -> str:
    return "-".join(tags)
```

```python
# good
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


def cache_key(tags: Iterable[str]) -> str:
    return "-".join(sorted(tags))
```

Python salts string hashes with a per-process random seed, so a set of the same strings iterates
differently in every run. The four tags `alpha`, `beta`, `gamma`, `delta` joined in three
consecutive runs gave `gamma-alpha-delta-beta`, `alpha-gamma-beta-delta`, and
`gamma-delta-beta-alpha`.

That is why the bug survives testing. Within one process the order is stable, so a test written and
run in the same interpreter passes, and the cache misses in production instead. Setting
`PYTHONHASHSEED=0` makes the order repeat, which is a debugging aid and not a fix.
