# Python FastAPI — craft (lazy)

Read only when the work is FastAPI or Pydantic HTTP under writing-python.
Lazy by design. SKILL still owns DONE, the gate, and no-suppression. This file is
how to type and structure FastAPI code without inventing a second stack.

## Hard non-goals

This ref is **craft only**. It does **not**:

- scaffold an app (no starter layout, no `create-app` template, no project generator)
- ship or design an auth product (no OAuth/JWT “platform”, no session framework)
- introduce or standardize an ORM (no SQLAlchemy/Tortoise schema skill, no migration kit)

Use the project’s existing app shape, auth, and data layer. Do not invent those here.

## 1. Request and response models

Type bodies and responses with Pydantic models (or `response_model=` / return
annotations). Do not leave handlers as untyped `dict` / `Any` bags.

```python
from __future__ import annotations

from pydantic import BaseModel, Field


class ItemCreate(BaseModel):
    name: str = Field(min_length=1)
    qty: int = Field(ge=0)


class ItemOut(BaseModel):
    id: int
    name: str
    qty: int
```

```python
from __future__ import annotations

from fastapi import FastAPI

from .schemas import ItemCreate, ItemOut

app = FastAPI()


@app.post("/items", response_model=ItemOut)
def create_item(body: ItemCreate) -> ItemOut:
    return ItemOut(id=1, name=body.name, qty=body.qty)
```

Prefer explicit models at the HTTP boundary. Keep domain types separate when the
project already has them; map at the edge instead of leaking ORM rows or internal
dicts into OpenAPI.

## 2. Depends() and B008

FastAPI dependency injection uses `Depends(...)` in parameter defaults. Ruff
B008 flags function calls in defaults; that is correct for mutable factories, but
`Depends` is the framework’s immutable DI marker.

**Config lives in the project**, not in this file. When the repo uses FastAPI
`Depends()`, set ruff’s immutable-calls list (see `python-conventions.sample.md`):

```toml
[tool.ruff.lint.flake8-bugbear]
extend-immutable-calls = ["fastapi.Depends", "fastapi.Query", "fastapi.Path"]
```

Do not scatter `# noqa: B008` on every handler. Fix the project config once.

```python
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, FastAPI


def get_store() -> dict[str, str]:
    return {}


app = FastAPI()


@app.get("/keys/{key}")
def read_key(
    key: str,
    store: Annotated[dict[str, str], Depends(get_store)],
) -> dict[str, str]:
    return {"key": key, "value": store.get(key, "")}
```

Prefer `Annotated[..., Depends(...)]` (FastAPI modern style) so the default slot
stays clean and types stay readable under basedpyright strict.

## 3. Typed responses and status codes

Return the declared model (or `Response` subtypes) and match status codes to the
contract. Prefer `response_model` + annotated return over untyped JSON.

```python
from __future__ import annotations

from fastapi import FastAPI, HTTPException, status

from .schemas import ItemOut

app = FastAPI()


@app.get("/items/{item_id}", response_model=ItemOut)
def get_item(item_id: int) -> ItemOut:
    if item_id < 1:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="missing")
    return ItemOut(id=item_id, name="demo", qty=0)
```

Error paths still type: raise `HTTPException` or return a typed error model the
project already uses. Do not invent a new error framework for one route.

## 4. Lifespan — startup and shutdown

Use the app **lifespan** context for shared resources (pools, clients). Avoid
import-time I/O (same rule as SKILL behavior) and avoid deprecated
`@app.on_event("startup")` on new code.

```python
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # connect / warm caches
    yield
    # close clients


app = FastAPI(lifespan=lifespan)
```

Put resource acquisition in lifespan (or explicit factories behind `Depends`),
not at module import. Keep lifespan thin: wire objects, do not embed business
flows.

## 5. Async boundaries

- `async def` routes when they await I/O (HTTP clients, DB drivers, queues).
- Plain `def` routes for CPU-bound or sync library work FastAPI runs in a thread
  pool — do not mark everything `async` by habit.
- Do not call blocking I/O inside `async def` without an offload the project
  already uses. That freezes the event loop.
- Keep async at the edges; pure helpers stay sync and easy to unit test.

```python
from __future__ import annotations

from typing import Annotated, Protocol

from fastapi import Depends, FastAPI


class JsonClient(Protocol):
    async def get_json(self, path: str) -> dict[str, object]: ...


def get_client() -> JsonClient:
    raise NotImplementedError  # project wires the real client


app = FastAPI()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/upstream")
async def upstream(
    client: Annotated[JsonClient, Depends(get_client)],
) -> dict[str, object]:
    data = await client.get_json("/v1/ping")
    return {"upstream": data}
```

Use the project’s real client type behind `Depends`. Do not add a new HTTP stack
for one handler.

## 6. Do not invent frameworks

Stay inside FastAPI + the project’s existing layers:

- routers, dependencies, and models as the project already structures them
- no new mini-framework, plugin bus, or “service locator” on top of `Depends`
- no second validation stack beside Pydantic for the same boundary
- no ORM or auth product introduced “while we are here”

If the project lacks a pattern, add the smallest typed handler that passes the
gate. Defer architecture inventions to an explicit design task, not a route edit.

## 7. Preserve fields the current model does not know

Pydantic ignores extra input fields by default, so an edit that writes only `model_dump()` can erase
fields added by a newer writer. During a rollout, use `model_config = ConfigDict(extra="allow")`,
which Pydantic 2.12.5 then includes in `model_dump()`, or keep the raw mapping and merge only the
fields this version owns.
