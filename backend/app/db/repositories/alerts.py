"""Reading the alert stream back.

`verdicts.py` writes an alert; this reads one. They are separate modules because
the write path runs inside ingest with a verdict in hand, and the read path runs
inside a request handler with nothing but an id and some filters.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories import as_utc
from app.schemas.alerts import AlertSummary
from app.schemas.common import AlertStatus, HumanDecision, RootCauseType, Severity, Variable
from app.schemas.inference import InferenceVerdict

#: `acknowledged` and `human_decision` are derived here rather than stored
#: (ADR-0053 §2). Making them columns would mean an UPDATE against the row
#: recording that the alert was raised, which §13.3 forbids. Both default on
#: `AlertSummary`, so a reader that skips this join returns a well-formed alert
#: claiming nobody has looked at it — nothing raises, and an operator sees an
#: untouched alert they personally dismissed.
#:
#: The subquery orders by `created_at` **and then by `id`**, which is not
#: belt-and-braces. SQLite's `CURRENT_TIMESTAMP` has one-second resolution:
#: two decisions recorded on one alert inside the same second carry an identical
#: timestamp — measured, both stamped `2026-09-20 21:22:32` — so ordering by it
#: alone is a tie, and a tie broken by the planner means the operator sees
#: whichever of two opposing verdicts came back first. `id` is monotonic and
#: breaks it the way the wall clock would have.
_LATEST_FEEDBACK = (
    "SELECT f2.id FROM feedback f2 WHERE f2.alert_id = a.id "
    "ORDER BY f2.created_at DESC, f2.id DESC LIMIT 1"
)

_ALERT_COLUMNS = (
    "a.id, a.station_id, a.raised_at, a.severity, a.root_cause, "
    "a.faulty_variable, a.anomaly_score, f.decision AS human_decision, c.closed_at"
)

#: Closure is its own append-only table (ADR-0062), at most one row per alert.
_CLOSURE = "LEFT JOIN alert_closures c ON c.alert_id = a.id "

_FROM = f"FROM alerts a LEFT JOIN feedback f ON f.id = ({_LATEST_FEEDBACK}) {_CLOSURE}"

#: `?status=` selects on whether the closure join found a row.
_STATUS = {AlertStatus.OPEN: "c.id IS NULL", AlertStatus.CLOSED: "c.id IS NOT NULL"}

#: Each filter §15.1 names, as a predicate beside the parameter it binds. Kept
#: as data rather than as a chain of `if`s so that adding one cannot silently
#: miss the parameter dictionary and bind nothing.
_FILTERS: tuple[tuple[str, str], ...] = (
    ("severity", "a.severity = :severity"),
    ("station_id", "a.station_id = :station_id"),
    ("root_cause", "a.root_cause = :root_cause"),
    ("variable", "a.faulty_variable = :variable"),
    ("since", "a.raised_at >= :since"),
    ("until", "a.raised_at <= :until"),
)


@dataclass(frozen=True)
class AlertWithVerdict:
    """What `/alerts/{id}` serves: the row, and the whole answer behind it."""

    alert: AlertSummary
    verdict: InferenceVerdict


async def list_alerts(
    session: AsyncSession,
    *,
    severity: Severity | None = None,
    station_id: str | None = None,
    root_cause: RootCauseType | None = None,
    variable: Variable | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    status: AlertStatus | None = None,
    limit: int,
    offset: int = 0,
) -> tuple[list[AlertSummary], int]:
    """One page of the alert stream, filtered and newest first, beside the full count.

    Returns `(page, total)`: `total` counts every row the filters match, not the
    page, so a caller can tell it holds only part of the stream (ADR-0067 §4).

    Filtering happens in the database rather than after it. The alert stream is
    the one table that grows with every flagged reading at every station, so a
    handler that loaded all of them to drop most would get slower in exactly the
    deployment where the page matters most.

    Newest first: §15.2's Command Centre is a stream, and an operator opening it
    wants what just happened rather than what happened when the network was
    seeded.
    """
    supplied: dict[str, Any] = {
        "severity": None if severity is None else severity.value,
        "station_id": station_id,
        "root_cause": None if root_cause is None else root_cause.value,
        "variable": None if variable is None else variable.value,
        "since": since,
        "until": until,
    }

    clauses = [predicate for name, predicate in _FILTERS if supplied[name] is not None]
    if status is not None:
        clauses.append(_STATUS[status])
    parameters = {name: value for name, value in supplied.items() if value is not None}

    where = ("WHERE " + " AND ".join(clauses) + " ") if clauses else ""

    counted = await session.execute(text(f"SELECT COUNT(*) {_FROM}{where}"), parameters)
    total = int(counted.scalar_one())

    statement = (
        f"SELECT {_ALERT_COLUMNS} {_FROM}{where}"
        "ORDER BY a.raised_at DESC, a.id DESC LIMIT :limit OFFSET :offset"
    )
    result = await session.execute(
        text(statement), {**parameters, "limit": limit, "offset": offset}
    )
    return [_summary(row) for row in result.mappings().all()], total


def _summary(row: Any) -> AlertSummary:
    """One joined row, with the two derived fields filled from it.

    `acknowledged` is "a human has recorded a decision", which is exactly "the
    left join found a row". Deriving it from the decision rather than storing it
    separately means the two cannot disagree.
    """
    faulty = row["faulty_variable"]
    decision = row["human_decision"]

    return AlertSummary(
        id=row["id"],
        station_id=row["station_id"],
        raised_at=as_utc(row["raised_at"]),
        severity=Severity(row["severity"]),
        root_cause=RootCauseType(row["root_cause"]),
        faulty_variable=None if faulty is None else Variable(faulty),
        anomaly_score=row["anomaly_score"],
        acknowledged=decision is not None,
        human_decision=None if decision is None else HumanDecision(decision),
        closed_at=None if row["closed_at"] is None else as_utc(row["closed_at"]),
    )


async def load_alert(session: AsyncSession, alert_id: str) -> AlertWithVerdict | None:
    """One alert and the verdict it was raised from, or None if no such alert."""
    statement = text(
        f"SELECT {_ALERT_COLUMNS}, v.payload AS payload "
        "FROM alerts a "
        "JOIN inference_verdicts v ON v.id = a.verdict_id "
        f"LEFT JOIN feedback f ON f.id = ({_LATEST_FEEDBACK}) "
        f"{_CLOSURE}"
        "WHERE a.id = :alert_id"
    )
    row = (await session.execute(statement, {"alert_id": alert_id})).mappings().one_or_none()
    if row is None:
        return None
    return AlertWithVerdict(alert=_summary(row), verdict=_verdict(row["payload"]))


def _verdict(payload: Any) -> InferenceVerdict:
    """Rebuild the frozen verdict from the column that stored it.

    Both shapes are handled because the two backends hand this column back
    differently: SQLite stores the JSON as text and returns the string
    `store_verdict` wrote, while PostgreSQL's `JSONB` comes back already parsed
    by the driver. Validating whichever arrived keeps one code path honest on
    both, rather than one that happens to work wherever it was last run.
    """
    if isinstance(payload, str | bytes | bytearray):
        return InferenceVerdict.model_validate_json(payload)
    return InferenceVerdict.model_validate(payload)


async def record_feedback(
    session: AsyncSession,
    *,
    alert_id: str,
    decision: HumanDecision,
    note: str | None,
    reviewer: str | None,
) -> datetime:
    """Append the operator's verdict on ours, and say when it was recorded.

    An append, never an update — §13.3 makes history append-only and ADR-0053 §2
    is explicit that changing one's mind writes a second row rather than editing
    the first. That is the same reason the reader above takes the *latest* row:
    the earlier decision stays on the record as evidence of what was believed
    when.
    """
    await session.execute(
        text(
            "INSERT INTO feedback (alert_id, decision, note, reviewer) "
            "VALUES (:alert_id, :decision, :note, :reviewer)"
        ),
        {
            "alert_id": alert_id,
            "decision": decision.value,
            "note": note,
            "reviewer": reviewer,
        },
    )
    # The row just inserted, by the table's own monotonic id. Correct inside the
    # inserting transaction, which is the only place this is called.
    recorded_at = await session.scalar(
        text("SELECT created_at FROM feedback WHERE alert_id = :alert_id ORDER BY id DESC LIMIT 1"),
        {"alert_id": alert_id},
    )
    return as_utc(recorded_at)
