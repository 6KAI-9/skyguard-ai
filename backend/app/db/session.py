"""Engine and session construction, with the SQLite pragmas that matter.

SQLite enforces foreign keys only when asked, per connection, every time. Left
at its default, a dangling `corrections.observation_id` inserts happily — which
would mean the test suite passes against a database with weaker guarantees than
the one the demo runs on, and that is the worst possible place for a difference
to hide. `create_sync_engine` and `create_async_engine_for` are therefore the
only supported ways to reach the database: anything calling SQLAlchemy's
`create_engine` directly gets a connection with the constraints switched off.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.core.config import settings


def _adapt_datetime(value: datetime) -> str:
    """Store a datetime in SQLite as an ISO-8601 string, normalised to UTC.

    Python 3.12 deprecated sqlite3's built-in adapter, and its replacement is
    ours to choose. This is the one place that choice gets made, and it enforces
    ROADMAP §6.5 while it is at it: a naive datetime is rejected rather than
    guessed at. Guessing is how a monsoon timestamp silently becomes a reading
    from five and a half hours in the future.
    """
    if value.tzinfo is None:
        raise ValueError(
            f"naive datetime {value!r} cannot be stored. ROADMAP §6.5: timestamps are "
            "timezone-aware UTC. Attach a timezone at the boundary that parsed it."
        )
    return value.astimezone(UTC).isoformat()


sqlite3.register_adapter(datetime, _adapt_datetime)


def _configure_sqlite(dbapi_connection: Any, _record: Any) -> None:
    """Apply the per-connection pragmas SQLite needs to behave like a database.

    - ``foreign_keys``: off by default; without it referential integrity is
      decorative and an orphan correction is accepted silently.
    - ``journal_mode=WAL``: readers stop blocking the writer, which is what lets
      the live stream and the dashboard coexist in local development
      (ROADMAP §7 specifies SQLite + WAL).
    """
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
    finally:
        cursor.close()


def _register_sqlite_pragmas(engine: Engine | AsyncEngine) -> None:
    """Attach the pragma listener when — and only when — the target is SQLite."""
    if engine.dialect.name != "sqlite":
        return
    target = engine.sync_engine if isinstance(engine, AsyncEngine) else engine
    event.listens_for(target, "connect")(_configure_sqlite)


def create_sync_engine(url: str | None = None, **kwargs: Any) -> Engine:
    """A synchronous engine. Used by Alembic and by the migration tests."""
    engine = create_engine(url or settings.sync_database_url, **kwargs)
    _register_sqlite_pragmas(engine)
    return engine


def create_async_engine_for(url: str | None = None, **kwargs: Any) -> AsyncEngine:
    """The async engine the application itself runs on."""
    engine = create_async_engine(url or settings.database_url, **kwargs)
    _register_sqlite_pragmas(engine)
    return engine


def session_factory(engine: AsyncEngine) -> async_sessionmaker[Any]:
    """Session maker with `expire_on_commit` off.

    Committed objects stay readable afterwards, which is what request handlers
    and the WebSocket publisher both need — otherwise every attribute access
    after a commit fires a fresh query, or fails outright on a closed session.
    """
    return async_sessionmaker(engine, expire_on_commit=False)
