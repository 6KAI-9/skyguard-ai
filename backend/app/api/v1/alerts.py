"""Alert list, full XAI detail, and the human-in-the-loop feedback route (§15.1)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status

from app.api.v1 import fixtures
from app.schemas.alerts import (
    AlertDetail,
    AlertFeedback,
    AlertFeedbackAck,
    AlertList,
    AlertSummary,
)
from app.schemas.common import RootCauseType, Severity, Variable

router = APIRouter(prefix="/alerts", tags=["alerts"])

AlertId = Annotated[str, Path(alias="id", description="Alert handle, e.g. ALERT-0001")]


@router.get(
    "", response_model=AlertList, summary="Filter by severity, station, type, variable, time"
)
async def list_alerts(
    severity: Annotated[Severity | None, Query()] = None,
    station_id: Annotated[str | None, Query()] = None,
    root_cause: Annotated[RootCauseType | None, Query()] = None,
    variable: Annotated[Variable | None, Query()] = None,
    since: Annotated[datetime | None, Query()] = None,
    until: Annotated[datetime | None, Query()] = None,
) -> AlertList:
    """Every filter §15.1 names, applied in one pass.

    `total` is the count *after* filtering. Returning the unfiltered total would
    be more useful for pagination and is not what the field says, and a field
    that does not mean what it says is worse than a missing one.
    """
    selected: list[AlertSummary] = []
    for alert in fixtures.ALERTS:
        if severity is not None and alert.severity is not severity:
            continue
        if station_id is not None and alert.station_id != station_id:
            continue
        if root_cause is not None and alert.root_cause is not root_cause:
            continue
        if variable is not None and alert.faulty_variable is not variable:
            continue
        if since is not None and alert.raised_at < since:
            continue
        if until is not None and alert.raised_at > until:
            continue
        selected.append(alert)

    return AlertList(alerts=selected, total=len(selected))


def _require_alert(alert_id: str) -> AlertSummary:
    alert = fixtures.ALERTS_BY_ID.get(alert_id)
    if alert is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"unknown alert {alert_id!r}"
        )
    return alert


@router.get(
    "/{id}",
    response_model=AlertDetail,
    summary="Full XAI payload, evidence breakdown, correction",
)
async def get_alert(alert_id: AlertId) -> AlertDetail:
    return fixtures.alert_detail(_require_alert(alert_id))


@router.post(
    "/{id}/feedback",
    response_model=AlertFeedbackAck,
    summary="Human-in-the-loop label: confirmed / genuine / false alarm",
)
async def submit_feedback(alert_id: AlertId, feedback: AlertFeedback) -> AlertFeedbackAck:
    """Record the operator's verdict on ours.

    The mock does not persist — it acknowledges. Persisting into a module-level
    dict would make the mock stateful, and a stateful mock gives two teammates
    hitting the same server different answers, which is the one thing a contract
    mock must never do.
    """
    alert = _require_alert(alert_id)

    return AlertFeedbackAck(
        alert_id=alert.id,
        decision=feedback.decision,
        recorded_at=fixtures.FIXTURE_NOW,
    )
