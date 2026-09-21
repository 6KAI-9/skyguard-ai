"""Alerting: what a run of flagged verdicts becomes, and when it ends (ADR-0062).

**Detection is not decided here.** A reading is flagged when its damped score
reaches the bundle's ungated threshold (ADR-0051), and every false-alarm number
in `benchmarks/results/` describes exactly that per-reading flag. What this
module decides is how many *alerts* those flags become — which is a statement
about the operator's stream, not about the detector.

**One alert per fault episode, per faulty variable** (a human decision). While a
station has an open alert for a variable, a further flag on that variable
extends it and writes nothing. A flag on a different variable opens its own
alert: a thermometer fault and a hygrometer fault are two things to fix, and
two things an operator may decide differently about.

**An alert closes after `CLEAN_VERDICTS_TO_CLOSE` consecutive verdicts at the
station that are not a flag on its variable** (a human decision). Counted in
verdicts, never in wall hours: a station that goes silent has not recovered, it
has stopped talking, and a clock-based rule would close its alert anyway. The
closure is a row in `alert_closures`, never an UPDATE of the alert (§13.3), and
its instant is the reading's, so replaying history closes where it did live.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories import as_utc
from app.db.repositories.verdicts import raise_alert
from app.schemas.inference import InferenceVerdict

#: How many consecutive verdicts without a flag on an alert's variable close it.
#: A threshold we chose, not a measurement (ADR-0062): one would let an
#: intermittent fault open and close an alert every hour; more keeps a
#: recovered sensor's alert open for longer. On the hourly grid, three is three
#: scored hours of the variable behaving.
CLEAN_VERDICTS_TO_CLOSE = 3


@dataclass(frozen=True)
class AlertingOutcome:
    """Which alerts one verdict changed: the one it raised, and any it closed.

    Returned rather than published from here, because this runs inside the
    ingest transaction and a live client must never see a change that is then
    rolled back (ADR-0063). The caller publishes after commit.
    """

    raised: str | None = None
    closed: tuple[str, ...] = ()


_OPEN_ALERTS = text(
    "SELECT a.id, a.station_id, a.faulty_variable, a.raised_at FROM alerts a "
    "LEFT JOIN alert_closures c ON c.alert_id = a.id "
    "WHERE a.station_id = :station_id AND c.id IS NULL"
)

#: The latest flag on one variable since an alert was raised. `faulty_variable`
#: is null on a flag the tree could not attribute, and `= NULL` matches nothing
#: in SQL, so the predicate is chosen rather than bound.
_LAST_FLAG = (
    "SELECT max(observed_at) FROM inference_verdicts "
    "WHERE station_id = :station_id AND model_version = :model_version "
    "AND anomaly_score >= :threshold AND observed_at >= :raised_at AND {variable}"
)

_AFTER = text(
    "SELECT observed_at FROM inference_verdicts "
    "WHERE station_id = :station_id AND model_version = :model_version "
    "AND observed_at > :since ORDER BY observed_at LIMIT :limit"
)

_CLOSE = text(
    "INSERT INTO alert_closures (alert_id, closed_at, clean_verdicts) "
    "VALUES (:alert_id, :closed_at, :clean_verdicts)"
)


async def apply_alerting(
    session: AsyncSession,
    *,
    verdict_id: int,
    verdict: InferenceVerdict,
    threshold: float,
    model_version: str,
) -> AlertingOutcome:
    """Raise, extend or close alerts for one stored verdict, and say which changed.

    Must be called in the order the readings were observed: a closure counts
    the verdicts that follow a flag, so running it out of order would count a
    reading that has not happened yet.
    """
    flagged = verdict.anomaly.score >= threshold
    faulty = verdict.root_cause.faulty_variable
    key = None if faulty is None else faulty.value

    open_alerts = list(await session.execute(_OPEN_ALERTS, {"station_id": verdict.station_id}))

    raised: str | None = None
    if flagged and not any(alert.faulty_variable == key for alert in open_alerts):
        raised = await raise_alert(session, verdict_id=verdict_id, verdict=verdict)

    closed: list[str] = []
    for alert in open_alerts:
        if flagged and alert.faulty_variable == key:
            continue  # this verdict extends the episode; it cannot also end it
        if await _close_if_recovered(
            session, alert, threshold=threshold, model_version=model_version
        ):
            closed.append(str(alert.id))

    return AlertingOutcome(raised=raised, closed=tuple(closed))


async def _close_if_recovered(
    session: AsyncSession, alert: Any, *, threshold: float, model_version: str
) -> bool:
    """Write the closure once enough verdicts have followed the variable's last flag."""
    parameters: dict[str, Any] = {
        "station_id": alert.station_id,
        "model_version": model_version,
        "threshold": threshold,
        "raised_at": as_utc(alert.raised_at),
    }
    if alert.faulty_variable is None:
        variable = "faulty_variable IS NULL"
    else:
        variable = "faulty_variable = :faulty_variable"
        parameters["faulty_variable"] = alert.faulty_variable

    last_flag = await session.scalar(text(_LAST_FLAG.format(variable=variable)), parameters)
    # An alert raised by an older bundle has no flag under this one; its own
    # raising instant is the last time anything said the variable was faulty.
    since = as_utc(alert.raised_at if last_flag is None else last_flag)

    clean = [
        as_utc(row.observed_at)
        for row in await session.execute(
            _AFTER,
            {
                "station_id": alert.station_id,
                "model_version": model_version,
                "since": since,
                "limit": CLEAN_VERDICTS_TO_CLOSE,
            },
        )
    ]
    if len(clean) < CLEAN_VERDICTS_TO_CLOSE:
        return False
    await session.execute(
        _CLOSE,
        {
            "alert_id": alert.id,
            "closed_at": clean[-1],
            "clean_verdicts": CLEAN_VERDICTS_TO_CLOSE,
        },
    )
    return True
