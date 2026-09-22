"""P7.6a: the live socket carries what the system actually said (ADR-0063).

The Day-2 socket sent the canonical verdict, one invented alert and a heartbeat,
then closed. It is now a subscription to a hub that ingest publishes into, so a
client sees each verdict and each alert change as it happens.

Three properties are pinned here because a live demo fails on each of them in a
way nothing else would notice:

- **Every client gets every frame, sequenced per connection.** `LiveFrame`'s own
  contract says a gap in `sequence` means dropped frames, so a slow client is
  told it fell behind rather than silently shown a stream with holes.
- **A slow client cannot stall the stream.** Its queue is bounded and the oldest
  frame is dropped; ingest never waits on a browser tab.
- **A client that disconnects leaves nothing behind** — §16.1's matrix row
  "WebSocket client disconnects mid-stream: server survives, no leak".

The socket is driven over raw ASGI on the test's own event loop, as
`test_contract_surface.py` does and for the reason it gives.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any

import canonical_fixtures as fixtures
import pytest

from app.services.live import LiveHub
from main import app

PATH = "/api/v1/ws/live"


@pytest.fixture
def hub() -> Iterator[LiveHub]:
    """A hub with a short heartbeat and a small queue, installed on the runtime."""
    live = LiveHub(capacity=4, heartbeat_seconds=0.05)
    original = app.state.runtime
    app.state.runtime = replace(original, live=live)
    try:
        yield live
    finally:
        app.state.runtime = original


class _Client:
    """One websocket connection, spoken as ASGI messages."""

    def __init__(self) -> None:
        self.inbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.frames: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.accepted = asyncio.Event()

    async def receive(self) -> dict[str, Any]:
        return await self.inbox.get()

    async def send(self, message: dict[str, Any]) -> None:
        if message["type"] == "websocket.accept":
            self.accepted.set()
        elif message["type"] == "websocket.send":
            await self.frames.put(json.loads(message["text"]))

    async def next_frame(self) -> dict[str, Any]:
        return await asyncio.wait_for(self.frames.get(), timeout=2.0)


def _scope() -> dict[str, Any]:
    return {
        "type": "websocket",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "scheme": "ws",
        "server": ("skyguard.test", 80),
        "client": ("test", 1234),
        "root_path": "",
        "path": PATH,
        "raw_path": PATH.encode(),
        "query_string": b"",
        "headers": [(b"host", b"skyguard.test")],
        "subprotocols": [],
        "state": {},
    }


@asynccontextmanager
async def _connected() -> AsyncIterator[tuple[_Client, asyncio.Task[None]]]:
    client = _Client()
    await client.inbox.put({"type": "websocket.connect"})
    task = asyncio.create_task(app(_scope(), client.receive, client.send))
    await asyncio.wait_for(client.accepted.wait(), timeout=2.0)
    try:
        yield client, task
    finally:
        await client.inbox.put({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(task, timeout=2.0)


async def _drain_heartbeats(client: _Client) -> dict[str, Any]:
    """The next frame that is not a heartbeat."""
    while True:
        frame = await client.next_frame()
        if frame["kind"] != "heartbeat":
            return frame


async def test_a_published_verdict_reaches_a_connected_client(hub: LiveHub) -> None:
    async with _connected() as (client, _):
        hub.publish_verdict(fixtures.CANONICAL_VERDICT)
        frame = await _drain_heartbeats(client)

    assert frame["kind"] == "verdict"
    assert frame["verdict"]["station_id"] == fixtures.CANONICAL_VERDICT.station_id


async def test_a_published_alert_reaches_a_connected_client(hub: LiveHub) -> None:
    async with _connected() as (client, _):
        hub.publish_alert(fixtures.ALERTS[0])
        frame = await _drain_heartbeats(client)

    assert frame["kind"] == "alert"
    assert frame["alert"]["id"] == fixtures.ALERTS[0].id


async def test_every_client_gets_every_frame(hub: LiveHub) -> None:
    async with _connected() as (first, _), _connected() as (second, _):
        hub.publish_verdict(fixtures.CANONICAL_VERDICT)
        frames = [await _drain_heartbeats(first), await _drain_heartbeats(second)]

    assert [frame["kind"] for frame in frames] == ["verdict", "verdict"]


async def test_sequence_is_monotonic_per_connection(hub: LiveHub) -> None:
    async with _connected() as (client, _):
        for _ in range(3):
            hub.publish_verdict(fixtures.CANONICAL_VERDICT)
        sequences = [(await client.next_frame())["sequence"] for _ in range(3)]

    assert sequences == sorted(sequences)
    assert len(set(sequences)) == 3


async def test_an_idle_connection_is_kept_alive_with_heartbeats(hub: LiveHub) -> None:
    async with _connected() as (client, _):
        frame = await client.next_frame()

    assert frame["kind"] == "heartbeat"


async def test_a_slow_client_is_told_it_fell_behind_not_shown_a_seamless_stream(
    hub: LiveHub,
) -> None:
    """Overflow drops the oldest frames, and the sequence gap says so."""
    subscription = hub.subscribe()
    try:
        for _ in range(hub.capacity + 2):
            hub.publish_verdict(fixtures.CANONICAL_VERDICT)

        assert subscription.dropped == 2
        first = json.loads(subscription.queue.get_nowait())
        assert first["sequence"] == 2, "the two oldest frames were dropped, visibly"
    finally:
        hub.unsubscribe(subscription)


async def test_a_client_that_disconnects_mid_stream_leaves_nothing_behind(
    hub: LiveHub,
) -> None:
    """§16.1: WebSocket client disconnects mid-stream — server survives, no leak."""
    async with _connected() as (client, task):
        hub.publish_verdict(fixtures.CANONICAL_VERDICT)
        await _drain_heartbeats(client)
        assert hub.subscribers == 1

    assert task.done() and task.exception() is None
    assert hub.subscribers == 0
    hub.publish_verdict(fixtures.CANONICAL_VERDICT)  # the server survives a publish to nobody
