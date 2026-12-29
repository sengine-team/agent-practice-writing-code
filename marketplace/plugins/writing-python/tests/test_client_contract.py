"""Contract tests for cancellation and bounded outbound concurrency."""

from __future__ import annotations

import asyncio
import runpy
from typing import TYPE_CHECKING, Protocol, cast

import pytest
from conftest import SKILL_DIR
from doc_markers import parse_document

if TYPE_CHECKING:
    from collections.abc import Awaitable
    from pathlib import Path


class Transport(Protocol):
    """The small boundary the wrapper needs from an outbound client."""

    async def fetch(self, item: str) -> str: ...


class DocumentedClient(Protocol):
    """The tested shape exported by the marked documentation example."""

    def fetch(self, item: str, *, timeout: float) -> Awaitable[str]: ...


class DocumentedClientFactory(Protocol):
    """Construct the documented client without widening the fake transport boundary."""

    def __call__(
        self, transport: Transport, *, max_in_flight: int
    ) -> DocumentedClient: ...


def _load_documented_client(tmp_path: Path) -> DocumentedClientFactory:
    examples = parse_document(SKILL_DIR / "python-idioms.md")
    example = next(
        item
        for item in examples
        if item.kind == "good" and "class OutboundClient" in item.body
    )
    source = tmp_path / "documented_outbound_client.py"
    source.write_text(example.body, encoding="utf-8")
    module = runpy.run_path(str(source))
    candidate = module.get("OutboundClient")
    assert isinstance(candidate, type)
    return cast("DocumentedClientFactory", candidate)


@pytest.fixture
def documented_client(tmp_path: Path) -> DocumentedClientFactory:
    """Load the exact marked good block instead of copying its implementation."""
    return _load_documented_client(tmp_path)


class FakeTransport:
    """A controllable transport that records cancellation and concurrency."""

    release: asyncio.Event
    changed: asyncio.Event
    active: int
    cancelled: int
    completed: int
    peak: int
    started: int

    def __init__(self) -> None:
        self.release = asyncio.Event()
        self.changed = asyncio.Event()
        self.active = 0
        self.cancelled = 0
        self.completed = 0
        self.peak = 0
        self.started = 0

    async def fetch(self, item: str) -> str:
        self.started += 1
        self.active += 1
        self.peak = max(self.peak, self.active)
        self.changed.set()
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        else:
            self.completed += 1
            return item
        finally:
            self.active -= 1
            self.changed.set()

    async def wait_until_active(self, expected: int) -> None:
        while self.active < expected:
            self.changed.clear()
            if self.active < expected:
                await self.changed.wait()

    async def wait_until_idle(self) -> None:
        while self.active != 0:
            self.changed.clear()
            if self.active != 0:
                await self.changed.wait()


async def ignores_timeout(transport: Transport, item: str, limit: float) -> str:
    """Faulty control that returns before cancelling its still-active task."""
    task = asyncio.create_task(transport.fetch(item))
    done, _ = await asyncio.wait({task}, timeout=limit)
    if done:
        return task.result()
    return item


async def unbounded_fetch_all(transport: Transport, items: list[str]) -> list[str]:
    """Faulty control that starts every call before waiting for any result."""
    return await asyncio.gather(*(transport.fetch(item) for item in items))


def test_timeout_cancels_a_hanging_call_and_releases_its_permit(
    documented_client: DocumentedClientFactory,
) -> None:
    async def scenario() -> None:
        transport = FakeTransport()
        client = documented_client(transport, max_in_flight=1)
        async with asyncio.timeout(0.5):
            with pytest.raises(TimeoutError):
                await client.fetch("one", timeout=0.01)

            assert transport.cancelled == 1
            assert transport.active == 0
            assert transport.completed == 0
            transport.release.set()
            assert transport.completed == 0
            assert await client.fetch("two", timeout=0.01) == "two"
            assert transport.completed == 1

    asyncio.run(scenario())


def test_limit_keeps_parked_calls_bounded_then_completes_them(
    documented_client: DocumentedClientFactory,
) -> None:
    async def scenario() -> None:
        transport = FakeTransport()
        client = documented_client(transport, max_in_flight=2)
        async with asyncio.timeout(0.5):
            items = [str(item) for item in range(5)]
            task = asyncio.gather(*(client.fetch(item, timeout=0.1) for item in items))
            await transport.wait_until_active(2)
            assert transport.active <= 2
            assert transport.peak <= 2
            assert transport.started == 2

            transport.release.set()
            assert await task == items
            assert transport.active == 0
            assert transport.started == 5

    asyncio.run(scenario())


def test_client_limit_must_be_positive(
    documented_client: DocumentedClientFactory,
) -> None:
    transport = FakeTransport()

    with pytest.raises(ValueError, match="max_in_flight must be positive"):
        documented_client(transport, max_in_flight=0)


def test_ignored_timeout_leaves_a_call_active_without_cancellation() -> None:
    async def scenario() -> None:
        transport = FakeTransport()
        async with asyncio.timeout(0.5):
            assert await ignores_timeout(transport, "one", limit=0.01) == "one"

            assert transport.active == 1
            assert transport.cancelled == 0
            transport.release.set()
            await transport.wait_until_idle()
            assert transport.completed == 1

    asyncio.run(scenario())


def test_unbounded_fan_out_reaches_the_input_peak() -> None:
    async def scenario() -> None:
        transport = FakeTransport()
        async with asyncio.timeout(0.5):
            items = [str(item) for item in range(5)]
            task = asyncio.create_task(unbounded_fetch_all(transport, items))

            await transport.wait_until_active(5)
            assert transport.peak == 5
            transport.release.set()
            assert await task == items
            assert transport.active == 0

    asyncio.run(scenario())
