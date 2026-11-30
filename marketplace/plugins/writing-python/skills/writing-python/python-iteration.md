---
example_python_version: "3.12"
---

# Iteration antipatterns (lazy)

Answers one question: is this loop or this generator doing what you think it is? Open it when
SKILL.md sends you here.

Most of the defects below pass `ruff check` and basedpyright cleanly under the strict config. That
is why this document exists.

Each pair names the defect, the fix, and either a measured number or the exact failure it produces.

Tool claims were checked with ruff 0.16.4 and basedpyright 1.39.10, which bundles pyright 1.1.412,
running on CPython 3.12.3. Timings name their own interpreter.

## Generators lose to list comprehensions when the consumer reads everything

Pass a list comprehension to `str.join`, `sum`, and `sorted`. Reserve the generator for `any` and
`all`.

These consumers read the whole sequence, and several materialize it internally anyway. The
generator then pays a resumed-frame cost per item and buys nothing back.

```python
# bad-behavior
from __future__ import annotations


def render(parts: list[str]) -> str:
    return ", ".join(p.strip() for p in parts)


def total(rows: list[int]) -> int:
    return sum(r * 2 for r in rows)


def ranked(names: list[str]) -> list[str]:
    return sorted(n.casefold() for n in names)
```

Wrap each argument in brackets. That is the whole fix.

```python
# good
from __future__ import annotations


def render(parts: list[str]) -> str:
    return ", ".join([p.strip() for p in parts])


def total(rows: list[int]) -> int:
    return sum([r * 2 for r in rows])


def ranked(names: list[str]) -> list[str]:
    return sorted([n.casefold() for n in names])
```

On CPython 3.14.6, joining a generator of a thousand strings measured 1.57 times slower than
joining the equivalent list comprehension. That is the comparison that matches the fix above.

When the elements need no transformation at all, skip the comprehension too and pass the list you
already hold. The same generator measured 5.11 times slower than joining a list that was already in
hand.

`set` and `tuple` want the same fix, but ruff already asks for it. `set(p for p in parts)` fires
`C401`, so that spelling never reaches review.

```python
# bad-gate
from __future__ import annotations


def unique(parts: list[str]) -> set[str]:
    return set(p.strip() for p in parts)
```

## Keep the generator for `any` and `all`, where early exit pays

This is the case laziness was built for. `any` stops at the first true result, and a list
comprehension has already built every element before `any` sees one.

```python
# good
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


def has_error(lines: Iterable[str]) -> bool:
    return any(line.startswith("ERROR") for line in lines)
```

On CPython 3.14.6, the generator measured 71 times faster than the list comprehension when the
predicate matched at index 2 of a thousand-element input.

So generators earn their place through early exit and bounded memory, not through general speed.

## A generator is a one-shot cursor, and the second pass is silent

Consume a generator twice and the second pass yields nothing. No exception, no warning, no
diagnostic. The count below is always zero.

```python
# bad-behavior
from __future__ import annotations


def summarize(rows: list[int]) -> tuple[int, int]:
    scaled = (r * 2 for r in rows)
    total = sum(scaled)
    count = sum(1 for _ in scaled)
    return total, count
```

Bind the list instead when a value is read more than once. `scaled = [r * 2 for r in rows]` fixes
this function and changes nothing else.

Two related traps sit beside it, and only one of them reaches you.

`len()` on a generator raises `TypeError` at runtime, but basedpyright rejects it first as
`reportArgumentType`, because `Generator` does not satisfy the `Sized` protocol. The gate stops
this one.

```python
# bad-gate
from __future__ import annotations


def count_matches(rows: list[int]) -> int:
    matches = (r for r in rows if r > 0)
    return len(matches)
```

Truthiness is the trap that gets through. A generator object is always truthy, whether or not it
will yield anything, so the function below returns `True` for empty input.

```python
# bad-behavior
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


def has_matches(rows: Iterable[int]) -> bool:
    matches = (r for r in rows if r > 0)
    return bool(matches)
```

Ask `any(r > 0 for r in rows)` instead. It answers the question the generator only pretends to.

## A guard that scans an iterator eats the data it guards

The guard below consumes the input up to and including the first match. The comprehension that
follows then starts after it, so the returned list is missing the very element the guard found.

```python
# bad-behavior
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator


def big_values(values: Iterator[int]) -> list[int]:
    if not any(v > 10 for v in values):
        return []
    return [v for v in values if v > 10]
```

Materialize once, then guard the list. A parameter typed `Iterator` is a warning sign wherever the
body reads it more than once.

```python
# good
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator


def big_values(values: Iterator[int]) -> list[int]:
    candidates = list(values)
    if not any(v > 10 for v in candidates):
        return []
    return [v for v in candidates if v > 10]
```

## Comprehensions are not twice as fast, so write the loop when the body needs one

Reach for a plain `for` loop the moment the body needs a statement. The speed argument for forcing
a comprehension is much smaller than its reputation.

The "comprehensions got twice as fast in 3.12" claim comes from a single-element benchmark, which
reproduced at 2.01 times on CPython 3.12.3. PEP 709 itself reports 11 percent for the pyperformance
`comprehensions` benchmark, and that published figure is the one to plan around.

PEP 709 removed a fixed per-comprehension setup cost. That cost is invisible next to the work of a
thousand items, so the saving shrinks as the input grows.

```python
# good
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


def partition(rows: Iterable[str]) -> tuple[list[str], list[str]]:
    kept: list[str] = []
    dropped: list[str] = []
    for row in rows:
        if row.strip():
            kept.append(row)
        else:
            dropped.append(row)
    return kept, dropped
```

## Do not hoist a bound method out of a loop

Call the method inline. Pre-binding it to a local was a real optimization once, and on current
interpreters it is a pessimization.

```python
# bad-behavior
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


class Tally:
    total: int = 0

    def add(self, value: int) -> None:
        self.total += value


def accumulate(values: Iterable[int]) -> int:
    tally = Tally()
    add = tally.add
    for value in values:
        add(value)
    return tally.total
```

The hoisted form measured 12 to 30 percent slower on CPython 3.11.15, 3.12.3, 3.13.14, and 3.14.6.
The interpreter specializes the inline attribute call, while the pre-bound method object takes a
slower generic path.

```python
# good
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable


class Tally:
    total: int = 0

    def add(self, value: int) -> None:
        self.total += value


def accumulate(values: Iterable[int]) -> int:
    tally = Tally()
    for value in values:
        tally.add(value)
    return tally.total
```

The example uses a side-effecting method deliberately. If the loop only appends a transformed value
to a list, ruff's `PERF401` flags it and asks for a list comprehension instead. The comprehension is
then the right answer.

## `zip` without `strict` hides a length mismatch

Pass `strict=True`. Ruff catches the omission as `B905`, so this pair is here for the failure mode,
not because it slips through.

```python
# bad-gate
from __future__ import annotations


def pair(names: list[str], scores: list[int]) -> dict[str, int]:
    return dict(zip(names, scores))
```

```python
# good
from __future__ import annotations


def pair(names: list[str], scores: list[int]) -> dict[str, int]:
    return dict(zip(names, scores, strict=True))
```

Silent truncation is only half the cost. When the inputs are iterators rather than lists, `zip`
stops at the first exhausted input. By then it has already pulled an item from every input listed
before it, and those pulled items are discarded. Inputs listed after the exhausted one keep their
remaining items, so reusing the iterators afterwards reads from misaligned positions.

## Never mutate a list while iterating it

Build a new sequence, then assign it back. Mutating in place while the loop runs skips elements.

```python
# bad-behavior
from __future__ import annotations


def drop_negatives(values: list[int]) -> None:
    for value in values:
        if value < 0:
            values.remove(value)


def normalize(names: set[str]) -> None:
    for name in names:
        if name.isupper():
            names.discard(name)
            names.add(name.lower())
```

Lists never raise here. The list iterator holds an index, so every removal shifts the tail down one
position and the loop steps straight over the next element. On CPython 3.12.3, `[1, -1, -2, 3]`
leaves `[1, -2, 3]`, because the loop stepped over the second negative.

Dicts are the safer case, but only sometimes, and the difference is which key you delete. Delete the
key the loop is currently visiting and insert another, and you get `RuntimeError: dictionary keys
changed during iteration`, reproduced on CPython 3.10.20, 3.11.15, 3.12.3, 3.13.14, and 3.14.6.
Delete a *different* key and insert one, and the same interpreters stay silent, because the size is
unchanged and the keys object survives.

So do not read the dict RuntimeError as a guarantee. It catches the form people write most often,
not the general case.

Sets check only the size. A paired `discard` and `add` leaves the size unchanged, so nothing fires.
On CPython 3.12.3, `normalize` ran its body 7 or 10 times over a six-element set depending on the
run, because values inserted during the loop were visited again. Hash randomization decides which,
so the defect is not even reproducible run to run.

```python
# good
from __future__ import annotations


def drop_negatives(values: list[int]) -> None:
    values[:] = [value for value in values if value >= 0]


def normalize(names: set[str]) -> None:
    for name in list(names):
        if name.isupper():
            names.discard(name)
            names.add(name.lower())
```

`values[:] =` rebinds the contents in place, so callers holding the same list still see the result.

`list(names)` snapshots the members before the loop starts. That is the same fix a dict needs.

## `groupby` groups runs, not keys, and `list()` empties it

Sort by the same key before grouping. `itertools.groupby` starts a new group whenever the key
changes between adjacent items, so unsorted input yields one group per run.

```python
# bad-behavior
from __future__ import annotations

from itertools import groupby
from operator import itemgetter


def totals(rows: list[tuple[str, int]]) -> dict[str, int]:
    return {
        key: sum(v for _, v in group) for key, group in groupby(rows, key=itemgetter(0))
    }


def snapshot(rows: list[tuple[str, int]]) -> list[tuple[str, list[tuple[str, int]]]]:
    return [(key, list(group)) for key, group in list(groupby(rows, key=itemgetter(0)))]
```

`totals` returns a plausible dict with wrong values. A repeated key appears in several runs, and
each later run overwrites the earlier entry rather than adding to it.

`snapshot` is worse, and the bug is the `list()` around `groupby`. Every group shares the one
source iterator, and advancing to the next group exhausts the previous one. Materializing the
groupby object advances through all of them first, so each inner `list(group)` then reads an
already-exhausted group and returns empty.

```python
# good
from __future__ import annotations

from itertools import groupby
from operator import itemgetter


def totals(rows: list[tuple[str, int]]) -> dict[str, int]:
    ordered = sorted(rows, key=itemgetter(0))
    return {
        key: sum(v for _, v in group)
        for key, group in groupby(ordered, key=itemgetter(0))
    }
```

Consume each group inside the loop that produced it. If you need the groups to outlive the loop,
copy each one with `list(group)` as you go.
