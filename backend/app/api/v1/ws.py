"""The live telemetry socket (§15.1 `WS /api/v1/ws/live`).

WebSocket routes cannot be described in OpenAPI — the 3.1 spec has no vocabulary
for them — so this one is frozen by the contract *test* rather than by the
published schema. The message envelope below is the actual contract, and it is
declared as a Pydantic model precisely so that it is generated into TypeScript
alongside everything else instead of being an untyped `any` on the client.

§15.3 warns that the live chart is a demo-killing risk: Recharts re-renders the
whole SVG per tick. The mitigation is client-side (cap the window, throttle to
~4 Hz, memoise), but the envelope helps by tagging every frame with its kind, so
a client can cheaply drop frame types it is not rendering.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import Field

from app.api.v1 import fixtures
from app.schemas.alerts import AlertSummary
from app.schemas.inference import ContractModel, InferenceVerdict

router = APIRouter(tags=["live"])


class LiveFrame(ContractModel):
    """One message on the live socket.

    A tagged envelope rather than a bare verdict: the socket carries telemetry,
    verdicts and alerts, and a client that has to guess which it received by
    probing for fields is a client that breaks when a field becomes optional.
    """

    kind: Literal["verdict", "alert", "heartbeat"]
    sequence: int = Field(ge=0, description="Monotonic per connection; gaps mean dropped frames")
    verdict: InferenceVerdict | None = None
    alert: AlertSummary | None = None


@router.websocket("/ws/live")
async def live(websocket: WebSocket) -> None:
    """Accept, send one frame of each kind, then follow the client's lead.

    The mock is deliberately finite. A Day-2 mock that streamed forever would
    make every frontend test hang waiting for an end that never comes; a client
    that wants a continuous stream can reconnect, and that exercises the
    reconnect path the demo will actually depend on.
    """
    await websocket.accept()
    try:
        await websocket.send_text(
            LiveFrame(
                kind="verdict", sequence=0, verdict=fixtures.CANONICAL_VERDICT
            ).model_dump_json()
        )
        await websocket.send_text(
            LiveFrame(kind="alert", sequence=1, alert=fixtures.ALERTS[0]).model_dump_json()
        )
        await websocket.send_text(LiveFrame(kind="heartbeat", sequence=2).model_dump_json())
        await websocket.close()
    except WebSocketDisconnect:
        # The client hung up mid-send. Normal, and not an error worth raising:
        # the connection is already gone by the time we would report it.
        return
