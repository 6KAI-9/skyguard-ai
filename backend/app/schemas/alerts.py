"""Alert list, the full XAI payload, and the human-in-the-loop feedback route.

§15.1's `/alerts/{id}` is described as "full XAI payload, evidence breakdown,
correction" — so an alert detail *contains* an `InferenceVerdict` rather than
re-describing one. Flattening the verdict into the alert would give us two
places where the evidence breakdown is defined, and they would drift.

The feedback route is where §13.5's human-in-the-loop loop closes. Its three
labels are a closed set (`HumanDecision`) because they are training signal:
free-text feedback cannot be counted, and "confirmed" versus "genuine" is
exactly the distinction the extreme-event guard is measured on.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.common import HumanDecision, RootCauseType, Severity, Variable
from app.schemas.inference import ContractModel, InferenceVerdict


class AlertSummary(ContractModel):
    """One row of the alert stream (§15.2 Command Centre)."""

    id: str
    station_id: str
    raised_at: datetime
    severity: Severity
    root_cause: RootCauseType
    faulty_variable: Variable | None = None
    anomaly_score: float = Field(ge=0.0, le=1.0)
    acknowledged: bool = False
    human_decision: HumanDecision | None = None
    #: When the episode ended: the reading that completed the clean run
    #: (ADR-0062). Null while the alert is open. Derived from `alert_closures`,
    #: never stored on the alert, which §13.3 keeps exactly as raised.
    closed_at: datetime | None = None


class AlertList(ContractModel):
    """§15.1 `/alerts` — filtered by severity, station, type, variable, time."""

    alerts: list[AlertSummary]
    total: int = Field(ge=0)


class AlertDetail(ContractModel):
    """§15.1 `/alerts/{id}` — the whole verdict, not a summary of it."""

    alert: AlertSummary
    verdict: InferenceVerdict


class AlertFeedback(ContractModel):
    """The operator's verdict on our verdict (§13.5).

    `note` is optional free text for the human's own record. It is deliberately
    not part of the label: the three-way decision is what gets counted.
    """

    decision: HumanDecision
    note: str | None = None
    reviewer: str | None = None


class AlertFeedbackAck(ContractModel):
    """What the UI gets back after recording a decision.

    Returns the stored decision rather than an empty 204 so the client can
    reconcile optimistic state without a second round trip.
    """

    alert_id: str
    decision: HumanDecision
    recorded_at: datetime
