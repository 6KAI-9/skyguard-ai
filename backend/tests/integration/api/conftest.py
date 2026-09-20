"""Gives the module-level app the runtime its lifespan would have built.

`test_mock_server.py` and `test_contract_surface.py` both drive `main.app`
directly over `httpx.ASGITransport`, which does not run lifespan events. That
was free while every handler served a fixture. From P7.4a two of them reach for
`app.state.runtime`, so something has to put it there.

**It points at a throwaway database and a bundle directory that does not
exist**, and both halves of that are deliberate. A test that fell back to
`settings` would open the developer's own `skyguard.db` and load the real 57 MB
bundle from `models/current` — so `/models/status` would report a temporal model
on a machine where `make train` had been run and none on a machine where it had
not. A suite whose answers depend on who is running it is not a suite.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from data_acquisition import STATIONS

from app.db.repositories.stations import seed_stations
from app.db.session import create_async_engine_for, create_sync_engine, session_factory
from app.services.runtime import Runtime
from main import app

BACKEND = Path(__file__).resolve().parents[3]

#: Never created. "No bundle" is a real production state — a fresh clone before
#: `make train` — and it is the one that keeps these tests deterministic.
ABSENT_BUNDLE = Path(__file__).resolve().parent / "_no_such_bundle_dir"


@pytest.fixture(autouse=True)
async def api_runtime(tmp_path_factory: pytest.TempPathFactory) -> AsyncIterator[None]:
    """A migrated, seeded database behind `main.app` for the length of one test."""
    directory = tmp_path_factory.mktemp("api-db")
    database = directory / "skyguard.db"

    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database.as_posix()}")
    command.upgrade(config, "head")

    seed_stations(create_sync_engine(f"sqlite:///{database.as_posix()}"), STATIONS)

    engine = create_async_engine_for(f"sqlite+aiosqlite:///{database.as_posix()}")
    app.state.runtime = Runtime(
        engine=engine,
        session_factory=session_factory(engine),
        model_dir=ABSENT_BUNDLE,
    )
    try:
        yield
    finally:
        await engine.dispose()
