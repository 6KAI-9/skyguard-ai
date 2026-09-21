"""P7.6b: the stream simulator replays a recorded station through ingest.

§19's demo is a live stream, and §3 says the demo runs with no internet. So the
"live" station is a recorded one: the committed station-year in `data/demo/`
(§6.3), replayed a reading at a time through the same `ingest` a real station's
readings go through, and published to `/ws/live` the same way (ADR-0063).

What these tests pin, each because the demo would fail on it without anything
else noticing:

- **The first reading streamed is one ingest can score.** Nothing loads
  vendored readings into the database — only stations are seeded — so a
  simulator that simply started streaming would have every reading refused for
  want of `CONTEXT_HOURS` of history. It backfills that history first, stored
  and never scored.
- **A restart resumes; it does not replay.** Observations are append-only
  (ADR-0005), so a simulator that started from the top of its file again would
  collide with every reading it had already sent.
- **It stops at the end of its file** rather than wrapping around, which would
  send readings stamped with instants already recorded.
- **It is off unless configured**, and does not start without a bundle able to
  score its station — a stream of refusals is not a demo.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import polars as pl
import pytest
from sqlalchemy import Engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

# The fitted bundle and the migrated database are test_ingest's own fixtures,
# imported rather than rebuilt: the bundle is the expensive part, and a second
# copy of its construction would be a second thing to keep honest.
from test_ingest import STATION, bundle, bundle_dir, clean, database  # noqa: F401

from app.core.config import Settings
from app.db.session import create_async_engine_for, session_factory
from app.services.ingest import CONTEXT_HOURS
from app.services.live import LiveHub
from app.services.registry import ModelBundle
from app.services.stream import StreamConfig, StreamSimulator, load_source
from main import create_app

DEMO = Path(__file__).resolve().parents[4] / "data" / "demo" / "AWS-001-2024.parquet"

#: Enough rows past the backfill to stream a few readings, few enough to be quick.
STREAMED = 4


@pytest.fixture
def source(clean: pl.DataFrame) -> pl.DataFrame:  # noqa: F811
    """The bundle's own station, backfill plus a short stream."""
    return clean[: CONTEXT_HOURS + STREAMED]


@asynccontextmanager
async def _sessions(url: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine_for(url)
    try:
        yield session_factory(engine)
    finally:
        await engine.dispose()


def _count(engine: Engine, table: str) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())


# ---------------------------------------------------------------------------
# The source
# ---------------------------------------------------------------------------


def test_the_committed_demo_station_year_loads_as_one_station_in_order() -> None:
    frame = load_source(DEMO)

    assert frame.columns == ["station_id", "time", "temperature", "pressure", "humidity"]
    assert frame["station_id"].unique().to_list() == ["AWS-001"]
    assert frame["time"].is_sorted()
    assert frame.height > CONTEXT_HOURS


def test_a_source_with_more_than_one_station_is_refused(tmp_path: Path) -> None:
    """One simulator streams one station; interleaving two is not a replay of either."""
    frame = load_source(DEMO)[:10]
    mixed = pl.concat([frame, frame.with_columns(pl.lit("AWS-002").alias("station_id"))])
    path = tmp_path / "mixed.parquet"
    mixed.write_parquet(path)

    with pytest.raises(ValueError, match="one station"):
        load_source(path)


# ---------------------------------------------------------------------------
# Backfill, step, resume, end
# ---------------------------------------------------------------------------


async def test_prepare_backfills_context_stored_and_never_scored(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle: ModelBundle,  # noqa: F811
) -> None:
    url, engine = database
    async with _sessions(url) as sessions:
        simulator = StreamSimulator(source=source, sessions=sessions, hub=LiveHub(), bundle=bundle)
        await simulator.prepare()

    assert _count(engine, "observations") == CONTEXT_HOURS
    assert _count(engine, "inference_verdicts") == 0


async def test_the_first_streamed_reading_is_scored(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle: ModelBundle,  # noqa: F811
) -> None:
    url, engine = database
    async with _sessions(url) as sessions:
        simulator = StreamSimulator(source=source, sessions=sessions, hub=LiveHub(), bundle=bundle)
        await simulator.prepare()
        outcome = await simulator.step()

    assert outcome is not None
    assert outcome.rejected == []
    assert [verdict.timestamp for verdict in outcome.verdicts] == [source["time"][CONTEXT_HOURS]]
    assert _count(engine, "inference_verdicts") == 1


async def test_a_streamed_verdict_reaches_the_live_hub(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle: ModelBundle,  # noqa: F811
) -> None:
    url, _ = database
    hub = LiveHub()
    subscription = hub.subscribe()
    async with _sessions(url) as sessions:
        simulator = StreamSimulator(source=source, sessions=sessions, hub=hub, bundle=bundle)
        await simulator.prepare()
        await simulator.step()

    frame = json.loads(subscription.queue.get_nowait())
    assert frame["kind"] == "verdict"
    assert frame["verdict"]["station_id"] == STATION


async def test_a_restarted_simulator_resumes_after_what_is_already_stored(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle: ModelBundle,  # noqa: F811
) -> None:
    """ADR-0005: a reading already recorded cannot be sent again."""
    url, engine = database
    async with _sessions(url) as sessions:
        first = StreamSimulator(source=source, sessions=sessions, hub=LiveHub(), bundle=bundle)
        await first.prepare()
        await first.step()

        second = StreamSimulator(source=source, sessions=sessions, hub=LiveHub(), bundle=bundle)
        await second.prepare()
        outcome = await second.step()

    assert outcome is not None
    assert outcome.rejected == []
    assert [verdict.timestamp for verdict in outcome.verdicts] == [
        source["time"][CONTEXT_HOURS + 1]
    ]
    assert _count(engine, "observations") == CONTEXT_HOURS + 2


async def test_run_streams_the_whole_file_and_then_stops(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle: ModelBundle,  # noqa: F811
) -> None:
    """No wrap-around: a second pass would resend instants already recorded."""
    url, engine = database
    async with _sessions(url) as sessions:
        simulator = StreamSimulator(
            source=source, sessions=sessions, hub=LiveHub(), bundle=bundle, interval_seconds=0.0
        )
        await asyncio.wait_for(simulator.run(), timeout=60.0)
        after_end = await simulator.step()

    assert after_end is None
    assert simulator.exhausted
    assert _count(engine, "observations") == source.height
    assert _count(engine, "inference_verdicts") == STREAMED


async def test_a_stream_that_fails_stops_and_says_why(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle: ModelBundle,  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A background task that dies silently leaves a dashboard frozen with no reason.

    The station is not in the registry, so the very first backfill insert fails.
    """
    url, _ = database
    unknown = source.with_columns(pl.lit("AWS-999").alias("station_id"))
    async with _sessions(url) as sessions:
        simulator = StreamSimulator(source=unknown, sessions=sessions, hub=LiveHub(), bundle=bundle)
        await asyncio.wait_for(simulator.run(), timeout=60.0)

    assert not simulator.running
    assert any(
        record.levelname == "ERROR" and "AWS-999" in record.getMessage()
        for record in caplog.records
    )


# ---------------------------------------------------------------------------
# The gate: off unless configured, and never started to stream refusals
# ---------------------------------------------------------------------------


def test_the_simulator_is_off_by_default() -> None:
    assert Settings(_env_file=None).simulator_enabled is False  # type: ignore[call-arg]


async def test_an_app_without_stream_config_runs_no_stream(
    database: tuple[str, Engine],  # noqa: F811
    bundle_dir: Path,  # noqa: F811
) -> None:
    url, _ = database
    app = create_app(database_url=url, model_dir=bundle_dir)
    async with app.router.lifespan_context(app):
        assert app.state.runtime.stream is None


async def test_a_configured_stream_without_a_bundle_does_not_start(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    tmp_path: Path,
) -> None:
    url, engine = database
    path = tmp_path / "source.parquet"
    source.write_parquet(path)

    app = create_app(
        database_url=url,
        model_dir=tmp_path / "no-bundle",
        stream=StreamConfig(source=path, interval_seconds=0.0),
    )
    async with app.router.lifespan_context(app):
        assert app.state.runtime.stream is None

    assert _count(engine, "observations") == 0


async def test_a_stream_for_a_station_the_bundle_cannot_score_does_not_start(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle_dir: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    url, engine = database
    path = tmp_path / "other.parquet"
    source.with_columns(pl.lit("AWS-002").alias("station_id")).write_parquet(path)

    app = create_app(
        database_url=url,
        model_dir=bundle_dir,
        stream=StreamConfig(source=path, interval_seconds=0.0),
    )
    async with app.router.lifespan_context(app):
        assert app.state.runtime.stream is None

    assert _count(engine, "observations") == 0


async def test_a_configured_app_streams_while_serving_and_stops_on_shutdown(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle_dir: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    url, engine = database
    path = tmp_path / "source.parquet"
    source.write_parquet(path)

    app = create_app(
        database_url=url,
        model_dir=bundle_dir,
        stream=StreamConfig(source=path, interval_seconds=0.0),
    )
    async with app.router.lifespan_context(app):
        stream = app.state.runtime.stream
        assert stream is not None
        for _ in range(600):
            if _count(engine, "inference_verdicts") > 0:
                break
            await asyncio.sleep(0.05)

    assert _count(engine, "inference_verdicts") > 0
    assert not stream.running
