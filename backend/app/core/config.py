"""Application settings.

One `DATABASE_URL` selects the backend (ADR-0005): PostgreSQL + TimescaleDB for
the demo and compose target, SQLite + WAL for the test suite and for a teammate
who has not started Docker. No application code branches on which one is in use.
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    @property
    def sync_database_url(self) -> str:
        """The same database, spelled for a synchronous driver.

        Alembic runs its migrations synchronously, so it needs the sync form of
        whatever `database_url` points at. Deriving it here keeps one URL in
        configuration instead of two that can quietly disagree about which
        database the migrations actually ran against.
        """
        return self.database_url.replace("+aiosqlite", "").replace("+asyncpg", "")


settings = Settings()
