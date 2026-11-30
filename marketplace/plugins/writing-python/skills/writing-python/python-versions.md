---
example_python_version: "3.12"
---

# Python version floors (lazy)

Answers one question: may I write this construct in this project? Open it when SKILL.md
sends you here. It is a lookup table, not a tutorial.

## Two steps to an answer

1. Read `requires-python` from the project's `pyproject.toml`. That is the floor, and once the
   project adopts `strict-config.toml` it is also what ruff reads.
2. Find the construct in the table. If its minimum is above the floor, take the backport or write
   the older spelling.

## Syntax has hard floors; typing does not

This asymmetry is the whole document.

Syntax fails at compile time. `match` needs 3.10, PEP 695 generics need 3.12, and t-strings need
3.14. Each is a `SyntaxError` on the release before.

A `SyntaxError` kills the module at import. So one 3.12 construct in a 3.11 project breaks every
file that imports it. No library softens that.

Typing names have no hard floor. Every symbol that lands in `typing` is reachable at any supported
floor through `typing_extensions`, usually before CPython ships it. A missing typing name is a
dependency question, never a version question.

## Capability table

| Construct | Minimum | How it fails below | Backport |
|---|---|---|---|
| `match` statement | 3.10 | `SyntaxError` | none |
| `X \| Y` in a runtime-evaluated annotation | 3.10 | `TypeError: unsupported operand type(s) for \|` when the annotation is evaluated | `typing.Union` |
| Parenthesized multi-item `with` | 3.10 | `SyntaxError` | none; use nested `with` or `ExitStack` |
| `except*` and `ExceptionGroup` | 3.11 | `SyntaxError` for `except*`; `NameError` for `ExceptionGroup` | `exceptiongroup` supplies the class, not the syntax |
| `tomllib` | 3.11 | `ModuleNotFoundError` | `tomli`, same API |
| PEP 695 type parameters and `type` aliases | 3.12 | `SyntaxError` | `TypeVar` plus `Generic`; `TypeAlias` |
| `@override` | 3.12 | `ImportError` from `typing` | `typing_extensions` 4.4.0 |
| f-string quote reuse (PEP 701) | 3.12 | `SyntaxError` | none; change the inner quotes |
| `itertools.batched` | 3.12 | `AttributeError` | `more-itertools`, or an `islice` loop |
| PEP 696 type parameter defaults | 3.13 | `SyntaxError` in PEP 695 syntax | `typing_extensions` 4.4.0 `TypeVar(default=...)`, old spelling only |
| `TypeIs` | 3.13 | `ImportError` from `typing` | `typing_extensions` 4.10.0 |
| `ReadOnly` in a `TypedDict` | 3.13 | `ImportError` from `typing` | `typing_extensions` 4.9.0 |
| t-strings (PEP 750) | 3.14 | `SyntaxError` | none |
| Unparenthesized `except A, B:` | 3.14 | `SyntaxError: multiple exception types must be parenthesized` | write `except (A, B):` |

Two rows need a caveat. `X | Y` parses at 3.9, because it is an ordinary binary operation. What
fails is evaluating it.

Parenthesized multi-item `with` compiles on CPython 3.9, but only as an accident of the PEG parser.
That is why 3.10 is the documented minimum, and the only one worth relying on.

Every failure mode in the table was reproduced on CPython 3.9 through 3.14.6 while writing it,
except the parenthesized `with`, which 3.9 accepts.

## The typing half: import from typing_extensions and move on

`strict-config.toml` sets `reportImplicitOverride`, so an overriding method needs the decorator. At a
3.11 floor `typing.override` does not exist yet, and the backport satisfies the gate unchanged.

```python
# good py=3.11
from __future__ import annotations

from typing_extensions import override


class Base:
    def run(self) -> int:
        return 0


class Child(Base):
    @override
    def run(self) -> int:
        return 1
```

Raise the floor to 3.12, and ruff's `UP035` flags that import and names `typing` as the replacement.
The migration is mechanical, not a search.

## The syntax half: ruff enforces whatever floor you declared

Because `strict-config.toml` carries no `target-version`, ruff reads `requires-python`. At a 3.12
floor `UP046` rejects the pre-PEP-695 spelling.

```python
# bad-gate
from __future__ import annotations

from typing import Generic, TypeVar

T = TypeVar("T")


class Box(Generic[T]):
    value: T
```

The same block is clean at a 3.11 floor, where `class Box[T]:` would be a `SyntaxError`. That is
what deleting `target-version` bought: ruff's advice tracks the project's own floor instead of a
version pinned inside the shared config.

At a 3.14 floor the newest syntax is simply available, and the future import is no longer needed.

```python
# good py=3.14
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from string.templatelib import Template


def greet(name: str) -> Template:
    return t"Hello {name}"
```

## Declare requires-python before adopting strict-config.toml

This is a precondition, not a suggestion. `strict-config.toml` ships no `target-version` and no
`[project]` table, so the project's own floor is the only thing Ruff can read. Without the key,
Ruff uses its version-specific default. The current upstream setting documents `py311`, while this
repository's lock currently uses Ruff 0.16.0. Neither default is a supported project contract.
Declare `requires-python` before copying the baseline so Ruff follows the project floor instead.

Ruff recommends `project.requires-python` over `target-version`; `target-version` overrides the
project declaration when both are present. [Ruff's target-version setting](https://docs.astral.sh/ruff/settings/#target-version)
documents both rules and the current default.

```toml
[project]
requires-python = ">=3.12"
```

Add that first, then copy the baseline in.

## Target 3.11 or later for new work

From the CPython developer guide's release schedule, not from measurement here:

- Python 3.9 reached end of life on 2025-10-31.
- Python 3.10 reaches end of life in October 2026.

So 3.11 is the lowest floor defensible for new work, and 3.12 is what this plugin's own examples
assume.

## Keep `from __future__ import annotations` until the floor is 3.14

Below 3.14, keep it. It is what lets a 3.9 or 3.10 project write `list[str]` and `int | str` in
annotations at all. SKILL.md section 3 requires it for that reason.

It is not deprecated. On CPython 3.14.6 the import runs clean under `-W error`. PEP 749 starts the
`DeprecationWarning` only after 3.13 reaches end of life in October 2029. Removal follows at least
two releases later.

Drop it only when the floor is 3.14 and nothing below. PEP 649 already defers evaluation there, so
the import buys nothing and costs the real annotation objects.

Measured on CPython 3.14.6, a dataclass field annotated `int` reports `{'x': <class 'int'>}` without
the import and `{'x': 'int'}` with it. Dataclasses, pydantic, and anything else that reads
`__annotations__` gets the string.

The import defers evaluation; it does not make the object constructible. On CPython 3.9 a dataclass
field annotated `int | str` defines fine with the import, then `typing.get_type_hints` on it raises
`TypeError: unsupported operand type(s) for |`. Any library that resolves annotations at runtime
needs the union to work at the floor. That is why the table lists `X | Y` at 3.10, even though it
parses earlier.
