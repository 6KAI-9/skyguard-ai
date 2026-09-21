"""The live hub: what ingest said, fanned out to every connected socket (ADR-0063).

One hub per process, held on the `Runtime`. Ingest publishes into it after the
transaction that recorded a verdict has committed; each `/ws/live` connection
holds one `Subscription` and drains it.

**Publishing never waits.** Each subscription's queue is bounded, and when a
client falls behind the *oldest* frame is dropped to make room. The alternative
— blocking until a slow browser tab reads — would let one idle client stall
ingest for the whole network. The drop is not silent: every frame is numbered
per subscription at publish time, dropped ones included, so the client sees the
gap `LiveFrame.sequence` promises it will see.

**Single event loop.** `publish_*` and `subscribe` are called from coroutines on
the loop that serves requests and sockets; nothing here is thread-safe, and
nothing needs to be.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories.alerts import load_alert
from app.schemas.alerts import AlertSummary
from app.schemas.inference import InferenceVerdict
from app.schemas.live import LiveFrame

#: Frames held for one client before the oldest is dropped. At the simulator's
#: pace this is minutes of stream, which a connected dashboard never nears.
DEFAULT_CAPACITY = 256

#: Seconds of silence before a heartbeat frame. Keeps idle connections open
#: through proxies, and is how a server notices a client that vanished without
#: a close frame: the next send fails.
DEFAULT_HEARTBEAT_SECONDS = 15.0


@dataclass(eq=False)
class Subscription:
    """One connection's view of the stream: its queue, its numbering, its losses."""

    queue: asyncio.Queue[str]
    sequence: int = 0
    dropped: int = 0

    def frame(
        self,
        kind: Literal["verdict", "alert", "heartbeat"],
        *,
        verdict: InferenceVerdict | None = None,
        alert: AlertSummary | None = None,
    ) -> str:
        """Number the next frame for this connection and serialise it."""
        text = LiveFrame(
            kind=kind, sequence=self.sequence, verdict=verdict, alert=alert
        ).model_dump_json()
        self.sequence += 1
        return text


@dataclass(eq=False)
class LiveHub:
    """Fan-out from ingest to every connected `/ws/live` client."""

    capacity: int = DEFAULT_CAPACITY
    heartbeat_seconds: float = DEFAULT_HEARTBEAT_SECONDS
    _subscriptions: set[Subscription] = field(default_factory=set)

    @property
    def subscribers(self) -> int:
        return len(self._subscriptions)

    def subscribe(self) -> Subscription:
        subscription = Subscription(queue=asyncio.Queue(maxsize=self.capacity))
        self._subscriptions.add(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        """Idempotent, so a `finally` can always call it."""
        self._subscriptions.discard(subscription)

    def publish_verdict(self, verdict: InferenceVerdict) -> None:
        for subscription in list(self._subscriptions):
            _offer(subscription, subscription.frame("verdict", verdict=verdict))

    def publish_alert(self, alert: AlertSummary) -> None:
        for subscription in list(self._subscriptions):
            _offer(subscription, subscription.frame("alert", alert=alert))


def _offer(subscription: Subscription, text: str) -> None:
    """Enqueue without waiting; on overflow drop the oldest and count it."""
    if subscription.queue.full():
        subscription.queue.get_nowait()
        subscription.dropped += 1
    subscription.queue.put_nowait(text)


async def publish_outcome(
    hub: LiveHub,
    session: AsyncSession,
    *,
    verdicts: list[InferenceVerdict],
    alert_changes: list[str],
) -> None:
    """Publish what one committed ingest said: its verdicts, then the alerts it changed.

    Call only **after** the ingest transaction has committed, so no client ever
    sees a verdict or an alert change that was rolled back. Verdicts go first,
    in observed order, because an alert frame refers to a verdict a client may
    want to have drawn already. Each changed alert is re-read so the frame
    carries its committed state — including `closed_at` for one that closed.
    """
    for verdict in sorted(verdicts, key=lambda row: (row.station_id, row.timestamp)):
        hub.publish_verdict(verdict)
    for alert_id in alert_changes:
        loaded = await load_alert(session, alert_id)
        if loaded is not None:
            hub.publish_alert(loaded.alert)
