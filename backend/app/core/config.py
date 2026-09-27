"""Application settings.

One `DATABASE_URL` selects the backend (ADR-0005): PostgreSQL + TimescaleDB for
the demo and compose target, SQLite + WAL for the test suite and for a teammate
who has not started Docker. No application code branches on which one is in use.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Async driver -> the sync driver Alembic should use for the same database.
# Spelled out rather than derived, because the mapping is not mechanical: SQLite
# drops to the stdlib driver and needs no suffix at all, while PostgreSQL must
# name `psycopg` explicitly — a bare `postgresql://` resolves to psycopg2, which
# this project does not depend on and which therefore fails at engine
# construction. See ADR-0009.
_SYNC_DRIVERS = {
    "aiosqlite": "",
    "asyncpg": "+psycopg",
}


class Settings(BaseSettings):
    """Runtime configuration, read from the environment or a local `.env`."""

    model_config = SettingsConfigDict(
        env_prefix="SKYGUARD_",
        env_file=".env",
        extra="ignore",
    )

    database_url: str = Field(
        default="sqlite+aiosqlite:///./skyguard.db",
        description="Async SQLAlchemy URL. Postgres in compose, SQLite locally.",
    )

    model_dir: Path = Field(
        default=Path("models/current"),
        description=(
            "Where `make train` writes the bundle ADR-0049 loads at startup. A "
            "missing directory is a reported state, not a crash: the service "
            "still serves, and readiness says the model registry is not ready."
        ),
    )

    simulator_enabled: bool = Field(
        default=False,
        description=(
            "Replay `simulator_source` through ingest while serving (ADR-0064). Off by "
            "default and in tests: a stream nobody asked for would write to whatever "
            "database the process is pointed at."
        ),
    )

    simulator_source: Path = Field(
        default=Path("data/demo"),
        description=(
            "One station's recorded Parquet, or a directory of them, one per station "
            "(ADR-0090). The committed demo network by default (§6.3)."
        ),
    )

    simulator_interval_seconds: float = Field(
        default=2.0,
        ge=0.0,
        description="Seconds between replayed readings. A pace for watching, not a measurement.",
    )

    cors_origins: list[str] = Field(
        default=["http://localhost:3000", "http://127.0.0.1:3000"],
        description=(
            "Browser origins allowed to read the API (ADR-0076). The console is served "
            "from its own port, so without this every fetch it makes is refused by the "
            "browser. A JSON list in `SKYGUARD_CORS_ORIGINS`; never a wildcard."
        ),
    )

    @property
    def sync_database_url(self) -> str:
        """The same database, spelled for a synchronous driver.

        Alembic runs its migrations synchronously, so it needs the sync form of
        whatever `database_url` points at. Deriving it here keeps one URL in
        configuration instead of two that can quietly disagree about which
        database the migrations actually ran against.

        An async driver with no known sync counterpart raises rather than being
        passed through: the pass-through case produces a URL that parses
        perfectly and then fails to import its driver, which is a failure that
        surfaces inside a container at migration time instead of here.
        """
        scheme, separator, remainder = self.database_url.partition("://")
        backend, plus, async_driver = scheme.partition("+")
        if not plus:
            return self.database_url
        if async_driver not in _SYNC_DRIVERS:
            raise ValueError(
                f"no synchronous driver is mapped for {async_driver!r}. Add one to "
                "_SYNC_DRIVERS and depend on it in pyproject.toml, or Alembic cannot "
                "migrate the database the application runs on."
            )
        return f"{backend}{_SYNC_DRIVERS[async_driver]}{separator}{remainder}"


settings = Settings()
