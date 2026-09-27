"""The stream simulator replays the whole network, not one station (ADR-0090).

ADR-0064 streamed one recorded station, so the Command Centre showed AWS-001
assessed and the other eight "never assessed" for the whole demo — a trust layer
over a network that watched one ninth of it. The simulator now replays every
station's committed year through ingest, in lockstep.

What these tests pin:

- **A directory is a network.** `SKYGUARD_SIMULATOR_SOURCE` may name one file
  (one station, as before) or a directory, whose every Parquet is one station.
  Two files claiming the same station are refused: two replays of one station
  would collide on every instant.
- **Every station is assessed.** One tick sends one reading per station, so
  every station in the network has a verdict after the first step.
- **Lockstep, one writer.** Stations are stepped one after another on one loop,
  never concurrently — SQLite has one writer, and a shared clock keeps the map
  showing one moment rather than nine.
- **One station's failure is its own.** A station whose step raises is stopped
  and logged; the rest of the network keeps streaming.
- **A station the bundle cannot score is left out, not fatal.** The others start.
- **FaultLab reaches every streamed station**, and still refuses one the
  network is not streaming.
"""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import polars as pl
import pytest
from data_acquisition import STATIONS
from sqlalchemy import Engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

# The fitted bundle and the migrated database are test_ingest's own fixtures.
from test_ingest import STATION, bundle, bundle_dir, clean, database  # noqa: F401

from app.db.session import create_async_engine_for, session_factory
from app.services.ingest import CONTEXT_HOURS, IngestOutcome
from app.services.live import LiveHub
from app.services.registry import ModelBundle, save_bundle
from app.services.stream import (
    StreamConfig,
    StreamNetwork,
    StreamSimulator,
    build_stream,
    load_sources,
)
from main import create_app

DEMO = Path(__file__).resolve().parents[4] / "data" / "demo"
SECOND = "AWS-002"
UNFITTED = "AWS-003"
STREAMED = 3
INJECT = "/api/v1/faultlab/inject"
PARKED_SECONDS = 600.0


@pytest.fixture
def source(clean: pl.DataFrame) -> pl.DataFrame:  # noqa: F811
    return clean[: CONTEXT_HOURS + STREAMED]


def _as(frame: pl.DataFrame, station: str) -> pl.DataFrame:
    return frame.with_columns(pl.lit(station).alias("station_id"))


@pytest.fixture
def network_bundle(bundle: ModelBundle) -> ModelBundle:  # noqa: F811
    """The fixture bundle, also able to score `SECOND` — the same fitted state twice."""
    return dataclasses.replace(
        bundle,
        stations={**bundle.stations, SECOND: bundle.stations[STATION]},
        guards={**bundle.guards, SECOND: bundle.guards[STATION]},
        scales={**bundle.scales, SECOND: bundle.scales[STATION]},
        multivariate={**bundle.multivariate, SECOND: bundle.multivariate[STATION]},
        histories={**bundle.histories, SECOND: _as(bundle.histories[STATION], SECOND)},
    )


@pytest.fixture
def network_dir(source: pl.DataFrame, tmp_path: Path) -> Path:
    directory = tmp_path / "demo"
    directory.mkdir()
    source.write_parquet(directory / f"{STATION}-2024.parquet")
    _as(source, SECOND).write_parquet(directory / f"{SECOND}-2024.parquet")
    return directory


@asynccontextmanager
async def _sessions(url: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine_for(url)
    try:
        yield session_factory(engine)
    finally:
        await engine.dispose()


def _verdicts_by_station(engine: Engine) -> dict[str, int]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT station_id, count(*) FROM inference_verdicts GROUP BY station_id")
        ).all()
    return {str(station): int(count) for station, count in rows}


def _frozen(station: str) -> dict[str, object]:
    return {
        "station_id": station,
        "fault_type": "FROZEN",
        "severity_band": "severe",
        "variable": "temperature",
        "seed": 1,
    }


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def test_a_directory_loads_one_source_per_station_in_station_order(network_dir: Path) -> None:
    frames = load_sources(network_dir)

    assert [frame["station_id"][0] for frame in frames] == [STATION, SECOND]


def test_a_single_file_is_still_a_network_of_one(network_dir: Path) -> None:
    frames = load_sources(network_dir / f"{SECOND}-2024.parquet")

    assert [frame["station_id"][0] for frame in frames] == [SECOND]


def test_two_files_for_one_station_are_refused(network_dir: Path, source: pl.DataFrame) -> None:
    source.write_parquet(network_dir / f"{STATION}-copy.parquet")

    with pytest.raises(ValueError, match=STATION):
        load_sources(network_dir)


def test_an_empty_directory_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no station"):
        load_sources(tmp_path)


def test_the_committed_demo_network_is_every_seeded_station() -> None:
    frames = load_sources(DEMO)

    assert [frame["station_id"][0] for frame in frames] == sorted(
        spec.station_id for spec in STATIONS
    )
    for frame in frames:
        assert frame.height > CONTEXT_HOURS


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------


async def test_a_station_the_bundle_cannot_score_is_left_out_and_the_rest_start(
    database: tuple[str, Engine],  # noqa: F811
    network_dir: Path,
    source: pl.DataFrame,
    network_bundle: ModelBundle,
) -> None:
    url, _ = database
    _as(source, UNFITTED).write_parquet(network_dir / f"{UNFITTED}-2024.parquet")

    async with _sessions(url) as sessions:
        network = build_stream(
            StreamConfig(source=network_dir),
            bundle=network_bundle,
            sessions=sessions,
            hub=LiveHub(),
        )

    assert network is not None
    assert network.station_ids == (STATION, SECOND)


# ---------------------------------------------------------------------------
# Stepping
# ---------------------------------------------------------------------------


async def test_one_step_assesses_every_station_in_the_network(
    database: tuple[str, Engine],  # noqa: F811
    network_dir: Path,
    network_bundle: ModelBundle,
) -> None:
    url, engine = database
    async with _sessions(url) as sessions:
        network = build_stream(
            StreamConfig(source=network_dir),
            bundle=network_bundle,
            sessions=sessions,
            hub=LiveHub(),
        )
        assert network is not None
        await network.prepare()
        outcomes = await network.step()

    assert len(outcomes) == 2
    assert _verdicts_by_station(engine) == {STATION: 1, SECOND: 1}


async def test_a_failing_station_stops_alone_and_the_network_keeps_streaming(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    network_bundle: ModelBundle,
) -> None:
    url, engine = database

    class Broken(StreamSimulator):
        """A collaborator double: the unit under test is the network, not a station."""

        async def step(self) -> IngestOutcome | None:
            raise RuntimeError("the instrument feed died")

    async with _sessions(url) as sessions:
        hub = LiveHub()
        network = StreamNetwork(
            simulators=(
                Broken(source=source, sessions=sessions, hub=hub, bundle=network_bundle),
                StreamSimulator(
                    source=_as(source, SECOND), sessions=sessions, hub=hub, bundle=network_bundle
                ),
            ),
            interval_seconds=0.0,
        )
        await network.run()

    assert _verdicts_by_station(engine) == {SECOND: STREAMED}
    assert network.streaming(STATION) is None
    assert not network.running


# ---------------------------------------------------------------------------
# Served: the lifespan streams the network, FaultLab reaches every station
# ---------------------------------------------------------------------------


async def test_the_served_network_assesses_and_faults_every_station(
    database: tuple[str, Engine],  # noqa: F811
    network_dir: Path,
    network_bundle: ModelBundle,
    tmp_path: Path,
) -> None:
    url, engine = database
    model_dir = tmp_path / "network-bundle"
    save_bundle(model_dir, network_bundle)

    app = create_app(
        database_url=url,
        model_dir=model_dir,
        stream=StreamConfig(source=network_dir, interval_seconds=PARKED_SECONDS),
    )
    async with app.router.lifespan_context(app):
        for _ in range(600):
            if len(_verdicts_by_station(engine)) == 2:
                break
            await asyncio.sleep(0.05)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://skyguard.test") as c:
            second = await c.post(INJECT, json=_frozen(SECOND))
            unstreamed = await c.post(INJECT, json=_frozen(UNFITTED))

    assert _verdicts_by_station(engine) == {STATION: 1, SECOND: 1}
    assert second.status_code == 202
    assert second.json()["station_id"] == SECOND
    assert unstreamed.status_code == 409
    assert UNFITTED in unstreamed.json()["detail"]
