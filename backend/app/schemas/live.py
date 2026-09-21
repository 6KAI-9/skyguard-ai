"""The live socket's message envelope (§15.1 `WS /api/v1/ws/live`).

WebSocket routes cannot be described in OpenAPI — the 3.1 spec has no vocabulary
for them — so this envelope is the socket's contract, frozen by test rather than
by the published schema. It lives in `schemas` rather than beside the route so
that `services.live`, which builds frames, does not import from the API layer.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.schemas.alerts import AlertSummary
from app.schemas.inference import ContractModel, InferenceVerdict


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
