# Python contracts (lazy)

Lightweight contracts for writing-python. Not a formal proof system. Use when
boundaries matter more than the happy path.

## Hard non-goals

- No Design-by-Contract product, decorator framework, or new package to install.
- No replacing tests with comments.
- No requiring contracts on every private helper.

## What to write (judgment)

1. **Preconditions** — what must be true for the function to be called (types, non-empty,
   auth already checked). Prefer type system + early raise/`ValueError` over silent coercion.
2. **Postconditions** — what callers may assume on success (normalized path, non-None return).
3. **Invariants** — state in one line what must stay true about the object’s internal state. Keep it
   cheap to check. Do not return a mutable alias that lets a caller break it.
4. **Failure** — explicit exceptions or `Result`-like returns; no silent swallow (see Behavior).

## Patterns

```python
def load_user(user_id: str) -> User:
    if not user_id.strip():
        raise ValueError("user_id must be non-empty")
    ...
```

Prefer validating at the **boundary** (API, CLI, worker entry) once; trust typed internals
after that. Duplicate checks deep inside only when the boundary is untrusted again.

## Tests

Contracts without tests rot. At least one test for the rejected precondition and one for
the successful postcondition path (see `python-testing.md`).
