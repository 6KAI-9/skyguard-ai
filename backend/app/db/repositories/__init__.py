"""Read and write paths over the schema, one module per thing they are about.

The one helper shared by all of them lives here, because both backends this
project supports hand back timestamps in different shapes and every repository
has to reconcile that before it can return a `datetime`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

__all__ = ["as_utc"]


def as_utc(value: Any) -> datetime:
    """Normalise whatever the driver returned into an aware UTC datetime.

    PostgreSQL returns a `datetime`; SQLite returns the ISO-8601 string that
    `app.db.session._adapt_datetime` wrote. A column filled by SQLite's own
    `CURRENT_TIMESTAMP` default arrives naive — and unlike that adapter, which
    *refuses* to guess a timezone for a caller's naive datetime, labelling this
    one UTC is not a guess: SQLite defines `CURRENT_TIMESTAMP` as UTC.

    The asymmetry is the point. At the boundary where a human or an external
    feed supplies a timestamp, missing information must be refused (§6.5). On
    the way back out of our own database, the timezone is a fact the schema
    already fixed.
    """
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
