"""§13.3's audit trail: queryable, and exportable in the words §13.3 used.

> The audit trail is queryable and exportable.

That sentence is the whole specification, and the shape of what follows comes
from taking it literally. An auditor asks two things — *what did you change, and
what was there before?* — so an audit row carries the raw reading beside the
proposed one, and it carries the reason in words. Both arrived in migration
`0002`; `0001` had nowhere to put either.

**The export uses §13.3's field names, not the column names.** The database
column is `proposed_value`, because from the writer's side that is what it is: a
proposal, never applied. §13.3 calls the field `corrected_value`, because from
the auditor's side that is what it is. The mapping is made here, once, and the
test that guards it reads its expected field list out of the roadmap rather than
out of this module — otherwise it would only be proving that the code agrees
with itself.

Read-only by construction: this module issues `SELECT` and nothing else, which
is the only kind of statement the append-only triggers of `0002` would let it
run against these tables anyway.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Engine, text

#: The trail, newest reading last. An audit is read forwards: the question is
#: almost always "what happened to this station over this window", and a
#: chronological answer is the one that can be read down the page.
_AUDIT_SQL = """
SELECT
    c.observation_id   AS observation_id,
    o.station_id       AS station_id,
    o.observed_at      AS observed_at,
    c.variable         AS variable,
    c.raw_value        AS raw_value,
    c.proposed_value   AS corrected_value,
    c.method           AS method,
    c.confidence       AS confidence,
    c.pi_lower         AS pi_lower,
    c.pi_upper         AS pi_upper,
    c.reason_text      AS reason_text,
    c.model_version    AS model_version,
    c.created_at       AS created_at
FROM corrections AS c
JOIN observations AS o ON o.id = c.observation_id
WHERE (:station_id IS NULL OR o.station_id = :station_id)
  AND (:start IS NULL OR o.observed_at >= :start)
  AND (:end IS NULL OR o.observed_at <= :end)
ORDER BY o.observed_at, c.id
"""


@dataclass(frozen=True)
class CorrectionAuditRow:
    """One correction, as §13.3 wants it read.

    Field order is export order, and the nine names §13.3 lists are all here.
    `station_id`, `observed_at` and `variable` are the three it does not name
    and no auditor could work without: a trail that cannot say *which station,
    when, which sensor* is a list of numbers.
    """

    observation_id: int
    station_id: str
    observed_at: datetime
    variable: str
    raw_value: float | None
    corrected_value: float
    method: str
    confidence: float
    prediction_interval: tuple[float, float] | None
    reason_text: str
    model_version: str
    created_at: datetime


def _as_datetime(value: Any) -> datetime:
    """Normalise whatever the driver handed back into an aware UTC datetime.

    PostgreSQL returns a `datetime`; SQLite returns the ISO-8601 string that
    `app.db.session._adapt_datetime` wrote. A `created_at` filled by SQLite's
    own `CURRENT_TIMESTAMP` default arrives naive — and unlike the adapter,
    which *refuses* to guess a timezone for a caller's naive datetime, labelling
    this one UTC is not a guess: SQLite defines `CURRENT_TIMESTAMP` as UTC.
    """
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def correction_audit(
    engine: Engine,
    *,
    station_id: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> list[CorrectionAuditRow]:
    """Every correction in the window, oldest first.

    All three filters are optional and each is independent, so the common
    questions — everything, this station, this station last Tuesday — are one
    call rather than three code paths. The bounds are inclusive at both ends:
    an auditor given "09:00 to 10:00" means the reading at 10:00 too.
    """
    parameters = {"station_id": station_id, "start": start, "end": end}

    with engine.connect() as connection:
        result = connection.execute(text(_AUDIT_SQL), parameters)
        rows = result.mappings().all()

    return [
        CorrectionAuditRow(
            observation_id=int(row["observation_id"]),
            station_id=str(row["station_id"]),
            observed_at=_as_datetime(row["observed_at"]),
            variable=str(row["variable"]),
            raw_value=None if row["raw_value"] is None else float(row["raw_value"]),
            corrected_value=float(row["corrected_value"]),
            method=str(row["method"]),
            confidence=float(row["confidence"]),
            # A half-open interval is not an interval. If either bound is
            # missing the correction was stored without one, and saying so is
            # more honest than exporting a bound that implies a width.
            prediction_interval=(
                None
                if row["pi_lower"] is None or row["pi_upper"] is None
                else (float(row["pi_lower"]), float(row["pi_upper"]))
            ),
            reason_text=str(row["reason_text"]),
            model_version=str(row["model_version"]),
            created_at=_as_datetime(row["created_at"]),
        )
        for row in rows
    ]


#: Export order, taken from the dataclass rather than restated. Reading it from
#: the type is what lets an empty export still emit a full header — and an
#: export with no header is not a well-formed export, it is a blank file.
_FIELD_NAMES = tuple(field.name for field in fields(CorrectionAuditRow))


def _jsonable(row: CorrectionAuditRow) -> dict[str, Any]:
    record: dict[str, Any] = asdict(row)
    record["observed_at"] = row.observed_at.isoformat()
    record["created_at"] = row.created_at.isoformat()
    record["prediction_interval"] = (
        None if row.prediction_interval is None else list(row.prediction_interval)
    )
    return record


def export_json(rows: Sequence[CorrectionAuditRow]) -> str:
    """The trail as JSON — the machine-readable half of "exportable"."""
    return json.dumps([_jsonable(row) for row in rows], indent=2)


def export_csv(rows: Sequence[CorrectionAuditRow]) -> str:
    """The trail as CSV — the half that opens in the spreadsheet an auditor uses.

    The prediction interval is one column holding `[30.9, 32.5]`, not two.
    Splitting it into `pi_lower` and `pi_upper` would read better in a
    spreadsheet and would quietly drop `prediction_interval` — a field §13.3
    names — from the export.
    """
    buffer = io.StringIO()
    # `lineterminator` is set because csv defaults to CRLF regardless of
    # platform, and this string is compared and committed as text.
    writer = csv.DictWriter(buffer, fieldnames=_FIELD_NAMES, lineterminator="\n")
    writer.writeheader()

    for row in rows:
        record = _jsonable(row)
        record["prediction_interval"] = (
            "" if row.prediction_interval is None else json.dumps(list(row.prediction_interval))
        )
        writer.writerow(record)

    return buffer.getvalue()
