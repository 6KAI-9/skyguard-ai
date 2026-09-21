"""The live telemetry socket (§15.1 `WS /api/v1/ws/live`), fed by the hub (ADR-0063).

WebSocket routes cannot be described in OpenAPI, so the envelope —
`schemas.live.LiveFrame` — is this route's contract, frozen by test.

Each connection subscribes to the process's `LiveHub` and relays what ingest
publishes: a `verdict` frame per scored reading and an `alert` frame whenever an
alert is raised or closes. After `heartbeat_seconds` of silence it sends a
`heartbeat`, which keeps the connection open and is how a vanished client is
noticed — the send fails.

**The subscription is released however the connection ends** — a close frame, a
dropped network, a failed send. §16.1's matrix row "WebSocket client disconnects
mid-stream: server survives, no leak" is exactly this `finally`.

§15.3 warns that the live chart is a demo-killing risk: Recharts re-renders the
whole SVG per tick. The mitigation is client-side (cap the window, throttle to
~4 Hz, memoise), but the envelope helps by tagging every frame with its kind, so
a client can cheaply drop frame types it is not rendering.
"""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.schemas.live import LiveFrame
from app.services.live import Subscription
from app.services.runtime import Runtime

__all__ = ["LiveFrame", "router"]

router = APIRouter(tags=["live"])


@router.websocket("/ws/live")
async def live(websocket: WebSocket) -> None:
    """Relay the hub to this client until it leaves; then let go of the subscription."""
    runtime: Runtime = websocket.app.state.runtime
    hub = runtime.live

    await websocket.accept()
    subscription = hub.subscribe()
    relay = asyncio.create_task(_relay(websocket, subscription, hub.heartbeat_seconds))
    departure = asyncio.create_task(_until_departure(websocket))
    try:
        await asyncio.wait({relay, departure}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        hub.unsubscribe(subscription)
        for task in (relay, departure):
            task.cancel()
        for task in (relay, departure):
            with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
                await task


async def _relay(websocket: WebSocket, subscription: Subscription, heartbeat: float) -> None:
    """Send each published frame; send a heartbeat after `heartbeat` seconds of quiet."""
    while True:
        try:
            text = await asyncio.wait_for(subscription.queue.get(), timeout=heartbeat)
        except TimeoutError:
            text = subscription.frame("heartbeat")
        await websocket.send_text(text)


async def _until_departure(websocket: WebSocket) -> None:
    """Return when the client leaves. Anything it sends is ignored: the socket is one-way."""
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return
