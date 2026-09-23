"""The two routes that stop being fixtures first: readiness and `/models/status`.

P7.4a. These two go first because everything else in P7.4 needs what they need —
a database reachable from a request handler, and a bundle loaded once at startup
rather than per request (ADR-0049) — and because both were telling a lie that had
been recorded as a follow-up since P7.1b: readiness reported `model_registry` as
not ready with the detail *"no trained model until P3"*, a string that was true
when it was written and has been wrong twice over since a bundle existed.

**The Day-2 determinism premise is retired here, deliberately and only here.**
`test_mock_server.py` asserts every GET is byte-identical across calls, on the
argument that a mock whose answers move produces frontend bugs that do not
exist. That argument is exactly right *for a mock*. Readiness is no longer one:
it reports the state of this process's dependencies at a real instant, and a
readiness probe that answered identically whether or not the database was up
would be worse than useless. So `checked_at` moves, and the test that required
it not to is amended rather than deleted — the determinism rule still binds
every route that has not yet been made real.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config

#: The vendored network (§6.2). Nine stations, and the seeding tests read their
#: expectations out of the acquisition module that defines them rather than
#: restating coordinates here — a restated latitude is a second source of truth
#: that can drift from the one the data was actually fetched against.
from data_acquisition import STATIONS as STATION_SPECS
from sqlalchemy import Engine, text

from app.db.repositories.stations import seed_stations
from app.db.session import create_sync_engine
from app.engine.channels.statistical import StatisticalChannel
from app.engine.channels.temporal import TemporalChannel
from app.schemas.system import DependencyState, ModelStatus, Readiness
from app.services.registry import ModelBundle, save_bundle
from main import create_app

BACKEND = Path(__file__).resolve().parents[3]

#: A directory that does not exist, which is how "no bundle" is spelled to
#: `create_app`. Passing None would mean "fall back to settings" and would
#: quietly load the real 57 MB bundle from `models/current` — so the
#: no-bundle tests would pass against a machine that has never trained and
#: fail against one that has. It is also the honest production case: a fresh
#: clone has no `models/current` until `make train` runs.
_ABSENT = Path(__file__).resolve().parent / "_no_such_bundle_dir"


def _alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def _migrated(tmp_path: Path, name: str = "skyguard.db") -> tuple[str, Engine]:
    """A migrated database, and the sync engine that reaches it."""
    path = tmp_path / name
    sync_url = f"sqlite:///{path.as_posix()}"
    command.upgrade(_alembic_config(sync_url), "head")
    return f"sqlite+aiosqlite:///{path.as_posix()}", create_sync_engine(sync_url)


def _temporal_channel() -> TemporalChannel:
    """A real, unfitted Channel C, so the bundle *contains* a temporal channel.

    `/models/status` reports whether a temporal model is loaded, and the honest
    way to test that is a bundle that has one and a bundle that does not. It is
    the real class, not a stand-in: an earlier stub declared `name = "temporal"`,
    an attribute no real channel has, and so agreed with a route that read it —
    `/models/status` said no temporal model was loaded while one was serving
    (ADR-0080). Constructing the channel fits nothing, so it costs no CPU.
    """
    return TemporalChannel()


def _bundle_dir(tmp_path: Path, *, temporal: bool = False) -> Path:
    """A cheap bundle on disk.

    Deliberately not the real one: `models/current` is a 57 MB pickle of
    LightGBM boosters, and a test suite that unpickles it per case is a test
    suite nobody runs. What is under test here is how the service *reports* a
    bundle, which a two-channel bundle exercises exactly as well.
    """
    directory = tmp_path / ("bundle-temporal" if temporal else "bundle")
    directory.mkdir()

    stations = {}
    for spec in STATION_SPECS[:2]:
        channels: list[object] = [StatisticalChannel()]
        if temporal:
            channels.append(_temporal_channel())
        stations[spec.station_id] = tuple(channels)

    save_bundle(directory, ModelBundle(version="test-bundle-7", stations=stations))
    return directory


@asynccontextmanager
async def _serving(
    *, database_url: str, model_dir: Path | None
) -> AsyncIterator[httpx.AsyncClient]:
    """Run the app through its real lifespan, then talk to it.

    `httpx.ASGITransport` does not run lifespan events, so entering
    `lifespan_context` by hand is what makes this a test of the wiring rather
    than of a half-constructed app. It also avoids a new dependency on
    `asgi-lifespan` for one line of behaviour (§1.1: no dependency without a
    justification, and "it saves a context manager" is not one).
    """
    app = create_app(database_url=database_url, model_dir=model_dir)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://skyguard.test") as c:
            yield c


def _dependency(readiness: Readiness, name: str) -> DependencyState:
    for dependency in readiness.dependencies:
        if dependency.name == name:
            return dependency
    raise AssertionError(f"readiness reported no {name!r} dependency: {readiness.dependencies}")


# ---------------------------------------------------------------------------
# Station seeding — the reference rows every other route reads
# ---------------------------------------------------------------------------


def test_seeding_inserts_the_whole_vendored_network(tmp_path: Path) -> None:
    _, engine = _migrated(tmp_path)

    inserted = seed_stations(engine, STATION_SPECS)

    with engine.connect() as conn:
        ids = {row[0] for row in conn.execute(text("SELECT id FROM stations"))}

    assert inserted == len(STATION_SPECS)
    assert ids == {spec.station_id for spec in STATION_SPECS}


def test_seeded_coordinates_come_from_the_acquisition_spec(tmp_path: Path) -> None:
    """The station the data was fetched *for* is the station that is stored."""
    _, engine = _migrated(tmp_path)
    seed_stations(engine, STATION_SPECS)

    expected = STATION_SPECS[0]
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT name, latitude, longitude, elevation_m, wmo_id, climate_zone "
                "FROM stations WHERE id = :id"
            ),
            {"id": expected.station_id},
        ).one()

    assert row.name == expected.name
    assert row.latitude == pytest.approx(expected.latitude)
    assert row.longitude == pytest.approx(expected.longitude)
    assert row.elevation_m == pytest.approx(float(expected.elevation_m))
    assert row.wmo_id == expected.meteostat_id
    assert row.climate_zone == expected.climate_zone


def test_seeding_twice_is_not_an_error_and_does_not_duplicate(tmp_path: Path) -> None:
    """`make seed` runs on every container start. It has to be idempotent."""
    _, engine = _migrated(tmp_path)

    seed_stations(engine, STATION_SPECS)
    second = seed_stations(engine, STATION_SPECS)

    with engine.connect() as conn:
        count = conn.execute(text("SELECT count(*) FROM stations")).scalar_one()

    assert second == 0, "the second run should insert nothing"
    assert count == len(STATION_SPECS)


# ---------------------------------------------------------------------------
# Readiness — real dependency state, not a Day-2 constant
# ---------------------------------------------------------------------------


async def test_readiness_reports_the_database_ready_when_it_is_migrated(tmp_path: Path) -> None:
    database_url, engine = _migrated(tmp_path)
    seed_stations(engine, STATION_SPECS)

    async with _serving(database_url=database_url, model_dir=_ABSENT) as client:
        response = await client.get("/api/v1/health")

    readiness = Readiness.model_validate(response.json())

    assert response.status_code == 200
    assert _dependency(readiness, "database").ready is True


async def test_readiness_reports_the_database_not_ready_when_it_is_unmigrated(
    tmp_path: Path,
) -> None:
    """An empty file is a reachable database with no schema, and that is not ready.

    This is the case that matters operationally: the container starts, the file
    or the server is there, and the migration has not run. A probe that only
    checked connectivity would report ready and then 500 on every query.
    """
    unmigrated = tmp_path / "empty.db"
    unmigrated.touch()

    async with _serving(
        database_url=f"sqlite+aiosqlite:///{unmigrated.as_posix()}", model_dir=_ABSENT
    ) as client:
        response = await client.get("/api/v1/health")

    readiness = Readiness.model_validate(response.json())

    assert readiness.ready is False
    assert _dependency(readiness, "database").ready is False


async def test_readiness_no_longer_claims_there_is_no_model_until_p3(tmp_path: Path) -> None:
    """The exact stale string STATE.md carried as follow-up 18. It must be gone."""
    database_url, _ = _migrated(tmp_path)

    async with _serving(database_url=database_url, model_dir=_ABSENT) as client:
        readiness = Readiness.model_validate((await client.get("/api/v1/health")).json())

    details = " ".join(dependency.detail or "" for dependency in readiness.dependencies)

    assert "until P3" not in details


async def test_readiness_names_the_loaded_bundle(tmp_path: Path) -> None:
    database_url, engine = _migrated(tmp_path)
    seed_stations(engine, STATION_SPECS)
    directory = _bundle_dir(tmp_path)

    async with _serving(database_url=database_url, model_dir=directory) as client:
        readiness = Readiness.model_validate((await client.get("/api/v1/health")).json())

    registry = _dependency(readiness, "model_registry")

    assert registry.ready is True
    assert "test-bundle-7" in (registry.detail or "")


async def test_readiness_is_the_conjunction_of_its_dependencies(tmp_path: Path) -> None:
    """`ready` must not be derivable differently from the way a caller derives it."""
    database_url, engine = _migrated(tmp_path)
    seed_stations(engine, STATION_SPECS)

    async with _serving(database_url=database_url, model_dir=_bundle_dir(tmp_path)) as client:
        both = Readiness.model_validate((await client.get("/api/v1/health")).json())

    async with _serving(database_url=database_url, model_dir=_ABSENT) as client:
        no_model = Readiness.model_validate((await client.get("/api/v1/health")).json())

    assert both.ready is True
    assert no_model.ready is False
    assert all(dependency.ready for dependency in both.dependencies)


async def test_readiness_is_timestamped_at_a_real_instant(tmp_path: Path) -> None:
    """`checked_at` is a clock reading now, not `FIXTURE_NOW`. §6.5: aware UTC."""
    database_url, _ = _migrated(tmp_path)
    before = datetime.now(UTC)

    async with _serving(database_url=database_url, model_dir=_ABSENT) as client:
        readiness = Readiness.model_validate((await client.get("/api/v1/health")).json())

    assert readiness.checked_at.tzinfo is not None
    assert before - timedelta(minutes=1) <= readiness.checked_at <= datetime.now(UTC)


async def test_liveness_still_answers_while_the_database_is_unusable(tmp_path: Path) -> None:
    """The whole reason the two routes are not collapsed (§15.1).

    Liveness must stay 200 so an orchestrator can tell a wedged process from a
    healthy one with a sick dependency. Readiness, on the same request cycle,
    must say no.
    """
    unusable = tmp_path / "nonexistent" / "skyguard.db"

    async with _serving(
        database_url=f"sqlite+aiosqlite:///{unusable.as_posix()}", model_dir=_ABSENT
    ) as client:
        liveness = await client.get("/health")
        readiness = await client.get("/api/v1/health")

    assert liveness.status_code == 200
    assert liveness.json() == {"status": "ok"}
    assert Readiness.model_validate(readiness.json()).ready is False


# ---------------------------------------------------------------------------
# /models/status — which model produced this, answerable without trust
# ---------------------------------------------------------------------------


async def test_model_status_reports_the_real_bundle_version(tmp_path: Path) -> None:
    database_url, _ = _migrated(tmp_path)

    async with _serving(database_url=database_url, model_dir=_bundle_dir(tmp_path)) as client:
        status = ModelStatus.model_validate((await client.get("/api/v1/models/status")).json())

    assert status.models, "a loaded bundle must be reported"
    assert {model.version for model in status.models} == {"test-bundle-7"}


async def test_model_status_names_one_model_per_fitted_station(tmp_path: Path) -> None:
    """§10.5: the channels are fitted per station, so the report is per station."""
    database_url, _ = _migrated(tmp_path)
    directory = _bundle_dir(tmp_path)

    async with _serving(database_url=database_url, model_dir=directory) as client:
        status = ModelStatus.model_validate((await client.get("/api/v1/models/status")).json())

    stations = {model.station_id for model in status.models if model.station_id is not None}

    assert stations == {spec.station_id for spec in STATION_SPECS[:2]}


async def test_model_status_says_so_when_no_bundle_is_loaded(tmp_path: Path) -> None:
    """A dashboard that looks identical with and without a model cannot tell you
    the model failed to load — the schema's own words."""
    database_url, _ = _migrated(tmp_path)

    async with _serving(database_url=database_url, model_dir=_ABSENT) as client:
        status = ModelStatus.model_validate((await client.get("/api/v1/models/status")).json())

    assert status.models == []
    assert status.temporal_model_loaded is False


async def test_model_status_reports_the_temporal_model_only_when_one_is_loaded(
    tmp_path: Path,
) -> None:
    database_url, _ = _migrated(tmp_path)

    async with _serving(database_url=database_url, model_dir=_bundle_dir(tmp_path)) as client:
        without = ModelStatus.model_validate((await client.get("/api/v1/models/status")).json())

    directory = _bundle_dir(tmp_path, temporal=True)
    async with _serving(database_url=database_url, model_dir=directory) as client:
        with_temporal = ModelStatus.model_validate(
            (await client.get("/api/v1/models/status")).json()
        )

    assert without.temporal_model_loaded is False
    assert with_temporal.temporal_model_loaded is True


async def test_model_status_carries_no_unsourced_metric(tmp_path: Path) -> None:
    """§14.6 applies to the API, not only to documents.

    Every metric this route emits must name the `benchmarks/results/*.json` it
    was copied from. The schema makes `source` required, so the way this could
    go wrong is a plausible-looking path that no run ever wrote — which is why
    the assertion is that the file exists, not that the field is non-empty.
    """
    database_url, _ = _migrated(tmp_path)

    async with _serving(database_url=database_url, model_dir=_bundle_dir(tmp_path)) as client:
        status = ModelStatus.model_validate((await client.get("/api/v1/models/status")).json())

    for model in status.models:
        for metric in model.metrics:
            assert (BACKEND.parent / metric.source).exists(), (
                f"{metric.name} cites {metric.source}, which no benchmark run wrote"
            )
