---
example_python_version: "3.12"
---

# Idioms the gate cannot fix (lazy)

Answers one question: which defects survive `ruff check` and `basedpyright`, and what to write
instead. Open it when SKILL.md sends you here.

A green gate is not a correct program. This document collects the cases where that gap is widest,
starting with the worst of them.

## When the linter names the defect and its suggested fix keeps it

Read this section first. Three shipped rules fire on real bugs and point at a rewrite that has the
same bug. Take the suggestion and the linter goes quiet while the defect ships.

### `PTH123` moves the encoding bug rather than fixing it

The defect is the missing `encoding=`, not the name of the function.

`open(path)` decodes using `locale.getencoding()`. That is UTF-8 on a typical Linux container and
cp1252 on a default Windows install. The same file parses on one machine and raises
`UnicodeDecodeError` on another.

```python
# bad-gate
from __future__ import annotations


def load(path: str) -> str:
    with open(path) as fh:
        return fh.read()
```

Ruff reports `PTH123` and tells you to use `Path.open()`. That method takes the same locale default,
so the rewrite passes both tools with the bug untouched.

```python
# bad-behavior
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def load(path: Path) -> str:
    with path.open() as fh:
        return fh.read()
```

Name the encoding instead. Use `path.read_text(encoding="utf-8")`, or
`path.open(encoding="utf-8")` when you need the handle. Binary mode has no encoding and is
unaffected.

The rule that catches both spellings is `PLW1514`. It is preview-only in ruff 0.16–0.17, so the
shipped `strict-config.toml` cannot enable it directly; `check_python_ast.py` enforces it instead
as `open-missing-encoding`.

### `SIM105` trades a silent swallow for a tidier silent swallow

`contextlib.suppress` is not a fix. It is the same discarded exception in one line instead of four.

```python
# bad-gate
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def discard(path: Path) -> None:
    try:
        path.unlink()
    except Exception:
        pass
```

Ruff reports `SIM105` and suggests `contextlib.suppress(Exception)`. Apply it and the gate is clean.
A permission error, a full disk, and a bug in the caller are all still discarded without a trace.

```python
# bad-behavior
from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def discard(path: Path) -> None:
    with contextlib.suppress(Exception):
        path.unlink()
```

Catch the exception you expect, and let the rest propagate. Here no handler is needed at
all: `path.unlink(missing_ok=True)` covers the one failure the code meant to tolerate.

Taking the suggestion costs a second thing. The shipped baseline now selects `BLE001`, `S110`, and
`S112`, so the `try`/`except`/`pass` version fails Ruff, while the `contextlib.suppress` rewrite
evades Ruff completely; `check_python_ast.py` catches `contextlib.suppress(Exception|BaseException)`
as `broad-contextlib-suppress`.

### The same suggestion makes an async task impossible to cancel

`asyncio.CancelledError` inherits from `BaseException`, not from `Exception`. Cancellation reaches a
coroutine by being raised at its next await point, and the coroutine cooperates by letting it
propagate.

A handler that swallows `BaseException` around an await eats the cancellation. The task keeps
running, `task.cancel()` appears to do nothing, and shutdown hangs until something forces it.

```python
# bad-gate
from __future__ import annotations

import asyncio


async def poll() -> None:
    try:
        await asyncio.sleep(1.0)
    except BaseException:
        pass
```

`SIM105` fires here with the same advice as before, and the suggested rewrite passes both tools.

```python
# bad-behavior
from __future__ import annotations

import asyncio
import contextlib


async def poll() -> None:
    with contextlib.suppress(BaseException):
        await asyncio.sleep(1.0)
```

Handle `CancelledError` explicitly when you need cleanup, then re-raise it. Handle every other
failure by its own type.

```python
# good
from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)


async def poll() -> None:
    try:
        await asyncio.sleep(1.0)
    except asyncio.CancelledError:
        logger.info("poll cancelled")
        raise
    except TimeoutError:
        logger.warning("poll timed out")
```

`contextlib.suppress` is fine when the suppressed type is narrow and named, such as
`suppress(FileNotFoundError)`. `Exception` and `BaseException` are not narrow.

## `Any` is enforced by judgment, not by the gate

`def f(x: Any) -> int` produces no diagnostic under the shipped configuration, and no configuration
change can fix that without breaking correct code.

SKILL.md section 4 treats `Any` as a last resort and section 3 forbids implicit `Any` from untyped
dependencies. Neither is gate-enforced. Both are yours to hold.

The two rules that would enforce them, `reportAny` and `reportExplicitAny`, are deliberately off.
The reason is measurable. The block below is exactly what section 3 rule 4 prescribes at an untyped
boundary: annotate the parsed result, read it, narrow it, and return a concrete type.

```python
# good
from __future__ import annotations

import tomllib
from typing import Any


def read_name(raw: str) -> str:
    data: dict[str, Any] = tomllib.loads(raw)
    name = data["name"]
    if not isinstance(name, str):
        msg = "name must be a string"
        raise TypeError(msg)
    return name
```

Measured on basedpyright 1.39.10 at `pythonVersion = "3.12"`, the block is clean under the shipped
config. Add `reportAny` and it reports one error on the subscript. Add `reportExplicitAny` and it
reports one error on the annotation. Both rules fire on correctly written boundary code.

The subscript is what makes `reportAny` fire. Reading the same key through `data.get("name")` yields
`Any | None` and reports nothing, so the defect is invisible in that shape. Do not conclude from a
quiet `.get` that the boundary is typed.

Suppressing those errors is not a way out either. The shipped config sets
`reportUnnecessaryTypeIgnoreComment`, so an ignore comment cannot be added and forgotten.

Pyright's strict mode still reports *inferred* `Any` through its `reportUnknown` family. The ungated
case is the one you wrote down on purpose. Judge each `Any` yourself: at a boundary you are about to
narrow, it is correct; anywhere else it is a gap.

## Concurrency: two defects the gate catches, two it does not

### A discarded `create_task` result can vanish mid-flight

The event loop holds only a weak reference to a task. Nothing else references a task whose result is
discarded, so the garbage collector may collect it while it is still running.

The failure is silent in both directions. The work never finishes, and because the task object is
gone there is no exception left to report.

```python
# bad-gate
from __future__ import annotations

import asyncio


async def upload(chunk: bytes) -> None:
    await asyncio.sleep(0)
    del chunk


async def main(chunks: list[bytes]) -> None:
    for chunk in chunks:
        asyncio.create_task(upload(chunk))
    await asyncio.sleep(5)
```

Ruff catches this as `RUF006`, and `RUF` is in the shipped `select` list. The rule asks you to store
a reference. Prefer `asyncio.TaskGroup`, which holds strong references and awaits every task before
the block exits.

### A coroutine called without `await` does nothing

Calling an `async def` function builds a coroutine object. Nothing runs until something awaits it.
Drop the result and the body never executes.

```python
# bad-gate
from __future__ import annotations

import asyncio


async def flush() -> None:
    await asyncio.sleep(0)


async def shutdown() -> None:
    flush()
```

basedpyright catches this as `reportUnusedCoroutine`, which strict mode enables. Ruff does not.

### Prefer `TaskGroup` to `gather`, and handle the `ExceptionGroup`

`asyncio.gather` does not cancel its siblings when one task raises. The remaining tasks keep running
against state the caller has already given up on. `TaskGroup` cancels them.

A `TaskGroup` failure surfaces as an `ExceptionGroup`, so the handler needs `except*` rather than
`except`. Both need Python 3.11 or later.

```python
# good
from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)


async def fetch(url: str) -> str:
    await asyncio.sleep(0)
    return url


async def fetch_all(urls: list[str]) -> list[str]:
    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(fetch(url)) for url in urls]
    except* OSError as failures:
        logger.warning("%d fetches failed", len(failures.exceptions))
        raise
    return [task.result() for task in tasks]
```

Reach for `gather` only when you genuinely want independent tasks to continue after a sibling fails,
and pass `return_exceptions=True` so the results are yours to inspect.

### Blocking calls inside a coroutine stop the whole loop

One event loop runs every coroutine on one thread. A synchronous call inside a coroutine freezes
every other task for its full duration, including the ones handling timeouts and heartbeats.

The shipped baseline selects `ASYNC210`–`ASYNC251`, so stdlib/HTTP blocking calls like `time.sleep`,
`open`, `subprocess.run`, and sync `requests`/`httpx` now fail Ruff (`bad-gate`):

```python
# bad-gate
from __future__ import annotations

import time


async def snapshot(rows: list[str]) -> str:
    time.sleep(0.5)
    return "\n".join(rows)
```

Custom synchronous CPU, database, or library calls still slip past both tools unchanged:

```python
# bad-behavior
from __future__ import annotations

import hashlib


async def hash_secret(secret: bytes, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", secret, salt, 200_000)
```

Move the blocking work off the loop with `await asyncio.to_thread(_render, rows)`, available since
Python 3.9. Use `await asyncio.sleep(...)` rather than `time.sleep(...)`, and an async client rather
than a synchronous one for network and file work.

Run with `asyncio.run(main(), debug=True)` during development. Debug mode logs any callback that
occupies the loop for more than 100 milliseconds, which finds these before a user does.

### Await splits a check from its write, and outbound work needs limits

An `await` can suspend the current task. A check followed by an `await` and a write can therefore
lose an update. Put the check and write under the same `asyncio.Lock`, or make the storage
operation atomic. A lock only protects its own process, so use the storage system's atomic
operation when more than one process writes the same record.

Every outbound call needs a deadline, and every caller-created work queue needs a bound. Apply the
deadline to the transport call after it has a permit, so time spent waiting for capacity does not
consume the call's deadline. `asyncio.Semaphore` bounds in-flight calls. It does not create an
owner for discarded tasks, so await the wrapper or run it in a `TaskGroup`.

```python
# bad-behavior
from __future__ import annotations

import asyncio


class Transport:
    async def fetch(self, item: str) -> str:
        await asyncio.sleep(0)
        return item


async def fetch_all(transport: Transport, items: list[str]) -> list[str]:
    return await asyncio.gather(*(transport.fetch(item) for item in items))
```

The code starts one call per item. A large input can exhaust connections or overload the remote
service, and no call has a deadline.

```python
# good
from __future__ import annotations

import asyncio
from typing import Protocol


class Transport(Protocol):
    async def fetch(self, item: str) -> str: ...


class OutboundClient:
    def __init__(self, transport: Transport, *, max_in_flight: int) -> None:
        if max_in_flight < 1:
            raise ValueError("max_in_flight must be positive")
        self._transport: Transport = transport
        self._semaphore: asyncio.Semaphore = asyncio.Semaphore(max_in_flight)

    async def fetch(self, item: str, *, timeout: float) -> str:
        async with self._semaphore:
            async with asyncio.timeout(timeout):
                return await self._transport.fetch(item)
```

Keep the permit's `async with` around the timed call. On timeout or cancellation, both context
managers unwind and release their resources. A batch also needs a bounded `asyncio.Queue` and a
fixed number of workers. Do not create one waiting task per input with `gather`.

## Unsafe standard-library defaults: enforced vs opt-in

The zero-FP codes below are now selected in the shipped `strict-config.toml` (`S113`, `S202`,
`S306`, `S506`, `S602`, `S605`, `DTZ003`, `DTZ004`, `DTZ005`, `G004`, `PLW1510`). The rows marked
*opt-in* still pass the shipped gate because their broader rules can fire on legitimate code.

| Defect | Why it bites | Fix | Ruff code (baseline vs opt-in) |
|---|---|---|---|
| `pickle.loads` on untrusted bytes | unpickling executes arbitrary code by design | JSON, or a signed format | `S301` (opt-in) |
| `yaml.load` without a safe loader | constructs arbitrary Python objects | `yaml.safe_load` | `S506` (baseline) |
| `subprocess(..., shell=True)` | the shell splits, globs, and expands the string | pass a list of arguments | `S602` (baseline) |
| `os.system` | always runs through a shell | `subprocess.run` with a list | `S605` (baseline) |
| `eval` and `exec` | run whatever the string says | parse the input properly | `S307`, `S102` (opt-in) |
| `tempfile.mktemp` | the name is checked, then used, so another process can win the race | `mkstemp` or `NamedTemporaryFile` | `S306` (baseline) |
| `random` for anything security-relevant | the generator is reproducible from its output | `secrets` | `S311` (opt-in, partial) |
| `assert` for validation | erased at compile time under `python -O` | raise the exception yourself | `S101` (opt-in) |
| `tarfile.extractall` without a filter | member paths can escape the destination directory | pass `filter="data"` | `S202` (baseline) |
| `datetime.now()` and `utcnow()` | naive objects; `utcnow().timestamp()` applies the local offset to a UTC value | `datetime.now(tz=datetime.UTC)` | `DTZ005`, `DTZ003` (baseline) |
| f-string in a logging call | formats even when the level is disabled, and destroys the template aggregation needs | `%s` placeholders and arguments | `G004` (baseline) |
| `subprocess.run` without `check=True` | a non-zero exit is returned, not raised | pass `check=True` (or `check=False` when inspecting) | `PLW1510` (baseline) |

Four rows need a caveat.

`S311` is not sufficient on its own. Measured on ruff 0.16.4 with `--select S`, a file calling
`random.random()`, `random.getrandbits(32)`, `random.shuffle(...)`, and `random.sample(...)` reported
`S311` on the first call only.

`ast.literal_eval` is not a safe sink. The CPython documentation withdrew that framing and warns it
can crash the interpreter on deeply nested input. No ruff rule flags it, confirmed by the same probe.

The `tarfile` `data` filter became the default only in Python 3.14. Pass `filter="data"` explicitly
on every version you support.

`utcnow()` is deprecated since Python 3.12 and is the worse of the two, because it returns a naive
object holding a UTC value. Any later `.timestamp()` or `astimezone()` call reads it as local time.

### What the baseline catches vs what stays silent

`PLW1510`, `G004`, and `DTZ005` now stop this block at the gate:

```python
# bad-gate
from __future__ import annotations

import datetime
import logging
import subprocess

logger = logging.getLogger(__name__)


def restore_raw(name: str) -> None:
    subprocess.run(["restore", name])
    logger.info(f"restored {name} at {datetime.datetime.now()}")
```

Opt-in security defects like untrusted `pickle.loads` still pass Ruff and basedpyright unchanged:

```python
# bad-behavior
from __future__ import annotations

import pickle


def load_untrusted(blob: bytes) -> object:
    return pickle.loads(blob)
```

```python
# good
from __future__ import annotations

import datetime
import json
import logging
import subprocess

logger = logging.getLogger(__name__)


def restore(blob: bytes, name: str) -> None:
    state = json.loads(blob)
    subprocess.run(["restore", name], check=True)
    logger.info(
        "restored %s at %s: %s", name, datetime.datetime.now(tz=datetime.UTC), state
    )
```

### Turning the rules on

`S` is the group to add first. The shipped `select` list omits it because it fires on legitimate
code, so adopt it with the one exemption tests always need.

```toml
[tool.ruff.lint]
select = ["E", "W", "F", "I", "B", "UP", "SIM", "C4", "PERF", "RET", "PT", "RUF",
          "FA", "PTH", "TC", "PIE", "PLE", "S", "DTZ", "G"]

[tool.ruff.lint.per-file-ignores]
"tests/**/*.py" = ["S101"]   # assert is the point of a test
```

Select `PLW1510` and `PLW1514` by code rather than taking all of `PLW`, which fires broadly. On ruff
0.16.4, `PLW1514` also needs `preview = true`.

None of this makes the gate sufficient. It moves a handful of judgment calls into the tool and
leaves the rest with you.
