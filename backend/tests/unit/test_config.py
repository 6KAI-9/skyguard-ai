"""The one URL, spelled two ways.

`Settings.database_url` is async; Alembic is synchronous. The translation
between them is the only place the two can disagree about which database the
migrations ran against, so it is tested against the thing that actually breaks:
whether a sync engine can be *constructed*, not whether a string looks right.
A URL that parses fine and then fails to import its driver is the failure mode
this file exists to catch — it hid until the container tried to migrate.
"""

from __future__ import annotations

from app.core.config import Settings
from app.db.session import create_sync_engine


def test_sqlite_async_url_drops_to_the_stdlib_driver() -> None:
    settings = Settings(database_url="sqlite+aiosqlite:///./skyguard.db")
    assert settings.sync_database_url == "sqlite:///./skyguard.db"


def test_postgres_async_url_maps_to_a_driver_we_actually_depend_on() -> None:
    """`postgresql://` alone means psycopg2, which is not in the dependency set.

    Leaving it bare is not a naming preference — it is a URL that resolves to a
    driver nobody installed, which is only discovered when something tries to
    open a connection.
    """
    settings = Settings(database_url="postgresql+asyncpg://sky:sky@db:5432/skyguard")
    assert settings.sync_database_url == "postgresql+psycopg://sky:sky@db:5432/skyguard"


def test_a_postgres_sync_engine_can_be_constructed() -> None:
    """The regression test for the container's `alembic upgrade head`.

    `create_engine` imports the DBAPI eagerly, so this fails at construction
    time if the driver is missing — no database server required.
    """
    settings = Settings(database_url="postgresql+asyncpg://sky:sky@db:5432/skyguard")
    engine = create_sync_engine(settings.sync_database_url)
    try:
        assert engine.dialect.driver == "psycopg"
    finally:
        engine.dispose()
