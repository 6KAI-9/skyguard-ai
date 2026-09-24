"""Alert list, full XAI detail, and the human-in-the-loop feedback route (§15.1).

P7.4c replaced these bodies. They served `fixtures.ALERTS` — invented rows at
stations (`AWS-042` and friends) the vendored network does not contain — which
is what let five teammates build the Command Centre before an engine existed.
The alerts are now the ones ingest raised, and the verdict behind each is the
payload written down when it was raised.

**Two of `AlertSummary`'s fields are not columns anywhere.** `acknowledged` and
`human_decision` come from the latest `feedback` row (ADR-0053 §2), and both
have defaults, so a handler that forgot them would serve a well-formed alert
claiming nobody had looked at it. The join lives in one place —
`db/repositories/alerts.py` — for exactly that reason.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status

from app.api.deps import SessionDep
from app.db.repositories import alerts as repository
from app.schemas.alerts import (
    AlertDetail,
    AlertFeedback,
    AlertFeedbackAck,
    AlertList,
)
from app.schemas.common import AlertStatus, RootCauseType, Severity, Variable

router = APIRouter(prefix="/alerts", tags=["alerts"])

AlertId = Annotated[str, Path(alias="id", description="Alert handle, e.g. ALERT-0001")]


#: How many alerts one page holds when the client does not say, and the most it
#: may ask for. The alert stream is the one table that grows with every flagged
#: reading at every station, so an unbounded default is the route that degrades
#: first under a flapping sensor (ADR-0067 §4).
#: <!-- threshold: page sizes, inputs rather than measurements -->
ALERT_PAGE_DEFAULT = 200
ALERT_PAGE_MAXIMUM = 1000


@router.get(
    "", response_model=AlertList, summary="Filter by severity, station, type, variable, time"
)
async def list_alerts(
    session: SessionDep,
    severity: Annotated[Severity | None, Query()] = None,
    station_id: Annotated[str | None, Query()] = None,
    root_cause: Annotated[RootCauseType | None, Query()] = None,
    variable: Annotated[Variable | None, Query()] = None,
    since: Annotated[datetime | None, Query()] = None,
    until: Annotated[datetime | None, Query()] = None,
    status: Annotated[
        AlertStatus | None,
        Query(description="open: the episode has not ended; closed: it has (ADR-0062)"),
    ] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=ALERT_PAGE_MAXIMUM, description="Alerts per page, newest first"),
    ] = ALERT_PAGE_DEFAULT,
    offset: Annotated[int, Query(ge=0, description="Alerts to skip before the page")] = 0,
) -> AlertList:
    """Every filter §15.1 names, applied in one pass.

    `total` is the count *after* filtering and *before* paging: every alert the
    filters match, so a client holding one page can see there are more.
    Returning the unfiltered total is not what the field says, and a field that
    does not mean what it says is worse than a missing one.
    """
    selected, total = await repository.list_alerts(
        session,
        severity=severity,
        station_id=station_id,
        root_cause=root_cause,
        variable=variable,
        since=since,
        until=until,
        status=status,
        limit=limit,
        offset=offset,
    )
    return AlertList(alerts=selected, total=total)


def _unknown_alert(alert_id: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail=f"unknown alert {alert_id!r}"
    )


@router.get(
    "/{id}",
    response_model=AlertDetail,
    summary="Full XAI payload, evidence breakdown, correction",
)
async def get_alert(alert_id: AlertId, session: SessionDep) -> AlertDetail:
    """The alert, and the whole verdict it was raised from.

    The verdict is read back out of `inference_verdicts.payload` rather than
    recomputed. Re-scoring the reading now would answer a different question —
    what the *current* bundle thinks — and could contradict the alert shown
    beside it on the page. §13.3 wants the record of what was decided, which is
    what was written down at the time.
    """
    found = await repository.load_alert(session, alert_id)
    if found is None:
        raise _unknown_alert(alert_id)
    return AlertDetail(alert=found.alert, verdict=found.verdict)


@router.post(
    "/{id}/feedback",
    response_model=AlertFeedbackAck,
    summary="Human-in-the-loop label: confirmed / genuine / false alarm",
)
async def submit_feedback(
    alert_id: AlertId, feedback: AlertFeedback, session: SessionDep
) -> AlertFeedbackAck:
    """Record the operator's verdict on ours, as a new row.

    **It persists here rather than at P7.5**, which STATE.md's P7.3 note allows
    ("this lands with P7.4c or P7.5"). The reason to take it now is that the
    `acknowledged` derivation ships in *this* unit, and a derivation whose only
    input can be produced by hand-inserting a row is half-tested. P7.5 keeps its
    alerting half.

    It does not edit history (§13.3). An operator who changes their mind writes a
    second row; the first stays as evidence of what was believed when, and the
    list route reads the latest.
    """
    if await repository.load_alert(session, alert_id) is None:
        raise _unknown_alert(alert_id)

    recorded_at = await repository.record_feedback(
        session,
        alert_id=alert_id,
        decision=feedback.decision,
        note=feedback.note,
        reviewer=feedback.reviewer,
    )
    await session.commit()

    return AlertFeedbackAck(
        alert_id=alert_id,
        decision=feedback.decision,
        recorded_at=recorded_at,
    )
