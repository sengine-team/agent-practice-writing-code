# Python typing — deep reference (Tier 2)

Read only when SKILL.md §3 sends you here. Lazy by design — not loaded with the skill.
Every example below is a complete, strict-clean module (it passes the plugin's own gate):
each starts with `from __future__ import annotations` and parks annotation-only imports under
`if TYPE_CHECKING:` (the `TC` rule), and uses py312 PEP 695 generics (`def f[T](...)`).

## Generics & TypeVar
Parameterize over a type instead of widening to `object`/`Any`.
```python
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence


def first[T](items: Sequence[T]) -> T:  # py312 generic syntax
    return items[0]
```
Bound a TypeVar when the body needs capabilities: `def f[T: (int, float)](x: T) -> T`.

## Variance (why §3.5 says Sequence for params, concrete returns)
`Sequence[T]` is covariant (read-only) so it accepts subtypes; `list[T]` is invariant because
you can write to it. Accept the covariant read-only form as a *parameter*; return the concrete
type so callers get the full interface.

## Protocol vs ABC — structural typing
Prefer `Protocol` for "anything shaped like this." The sanctioned way to tame an untyped
third-party object WITHOUT scattering ignores: declare a Protocol for the slice you use and
annotate the boundary to it. `Protocol` is a runtime base class, so it is a normal import (not
under `TYPE_CHECKING`).
```python
from __future__ import annotations

from typing import Protocol


class Reader(Protocol):
    def read(self, n: int, /) -> bytes: ...


def consume(r: Reader) -> bytes:
    return r.read(1024)
```

## @overload
Give callers precise return types per argument shape. Only the implementation has a body; the
typed overloads above it are `...` stubs and are not type-checked against that body.
```python
from __future__ import annotations

from typing import overload


@overload
def get(table: dict[str, str], key: str) -> str | None: ...
@overload
def get[T](table: dict[str, str], key: str, default: T) -> str | T: ...
def get[T](table: dict[str, str], key: str, default: T | None = None) -> str | T | None:
    return table.get(key, default)
```

## ParamSpec / Concatenate — typing decorators & wrappers
```python
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


def timed[**P, R](fn: Callable[P, R]) -> Callable[P, R]:
    def inner(*args: P.args, **kwargs: P.kwargs) -> R:
        return fn(*args, **kwargs)

    return inner
```

## Self
Return `Self` from fluent/clone methods so subclasses keep their type:
```python
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Self


class Builder:
    def with_x(self, x: int) -> Self: ...
```

## Narrowing tools: TypeGuard / TypeIs / assert_never
`TypeIs`/`TypeGuard` teach the checker a custom narrowing; `assert_never` makes a missed
enum/union case a type error instead of a silent fallthrough:
```python
from __future__ import annotations

from typing import assert_never


class A: ...


class B: ...


def handle(x: A | B) -> int:
    match x:
        case A():
            return 1
        case B():
            return 2
    assert_never(x)  # errors if a third variant is added
```

## TYPE_CHECKING blocks (pairs with ruff `TC`)
Imports used only in annotations go under `if TYPE_CHECKING:` (with `from __future__ import
annotations`), breaking import cycles and keeping runtime imports lean. `ruff --fix` moves them
for you — but it will NOT add the `from __future__ import annotations` line, so write that
yourself at the top of every module.
