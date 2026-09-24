"""P7.6c: FaultLab's inject button faults the running stream (§19's "Watch.").

Until now `POST /faultlab/inject` acknowledged an injection and did nothing —
the failure its own docstring called the worst available at a judging table.
It now faults the stream simulator's **upcoming** readings (ADR-0065): the
injectors of §9.1, sized by the station's own `sigma_r` from the bundle, applied
from the next unsent reading on. The faulted readings then go through ingest
like any other, so what the dashboard shows is the system catching them.

The refusals, decided by the human:

- **404** for a station the registry does not hold. `fixtures.STATIONS_BY_ID`
  is retired; a fixture-only station is as unknown as a typo.
- **409** when no stream is running, or it is streaming a different station:
  there is nothing to inject into, and a 202 would be the button that appears
  to work and does nothing.

Nothing already recorded is touched — observations are append-only (ADR-0005).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest
from fastapi import FastAPI
from sqlalchemy import Engine, text

# The fitted bundle and the migrated database are test_ingest's own fixtures.
from test_ingest import STATION, bundle, bundle_dir, clean, database  # noqa: F401

from app.db.session import create_async_engine_for, session_factory
from app.faultlab.injectors import SPIKE_K
from app.faultlab.scenarios import load_scenarios
from app.schemas.common import FaultType, SeverityBand, Variable
from app.services.ingest import CONTEXT_HOURS
from app.services.live import LiveHub
from app.services.registry import ModelBundle
from app.services.stream import StreamConfig, StreamSimulator
from main import app as module_app
from main import create_app

INJECT = "/api/v1/faultlab/inject"

#: Long enough that the stream sits still between its first step and the next
#: while a test injects and steps by hand; the lifespan cancels it on exit.
PARKED_SECONDS = 600.0


def _spike(station: str = STATION, **overrides: object) -> dict[str, object]:
    request: dict[str, object] = {
        "station_id": station,
        "fault_type": "SPIKE",
        "severity_band": "gross",
        "variable": "temperature",
        "seed": 4242,
    }
    request.update(overrides)
    return request


def _stored_temperature(engine: Engine, at: object) -> float:
    with engine.connect() as conn:
        return float(
            conn.execute(
                text(
                    "SELECT temperature_c FROM observations "
                    "WHERE station_id = :s AND observed_at = :at"
                ),
                {"s": STATION, "at": at},
            ).scalar_one()
        )


@asynccontextmanager
async def _streaming(
    url: str, engine: Engine, source: pl.DataFrame, model_dir: Path, tmp_path: Path
) -> AsyncIterator[tuple[httpx.AsyncClient, FastAPI]]:
    """An app whose stream has taken exactly one step and is parked."""
    path = tmp_path / "source.parquet"
    source.write_parquet(path)
    app = create_app(
        database_url=url,
        model_dir=model_dir,
        stream=StreamConfig(source=path, interval_seconds=PARKED_SECONDS),
    )
    async with app.router.lifespan_context(app):
        for _ in range(600):
            with engine.connect() as conn:
                if conn.execute(text("SELECT count(*) FROM inference_verdicts")).scalar_one():
                    break
            await asyncio.sleep(0.05)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://skyguard.test") as c:
            yield c, app


@pytest.fixture
def source(clean: pl.DataFrame) -> pl.DataFrame:  # noqa: F811
    return clean[: CONTEXT_HOURS + 30]


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------


async def _post_to_module_app(request: dict[str, object]) -> httpx.Response:
    """`main.app`, as conftest leaves it: a seeded registry and no stream."""
    transport = httpx.ASGITransport(app=module_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://skyguard.test") as client:
        return await client.post(INJECT, json=request)


async def test_inject_with_no_stream_running_is_409() -> None:
    response = await _post_to_module_app(_spike())

    assert response.status_code == 409
    assert "stream" in response.json()["detail"]


async def test_a_station_only_the_day_two_fixtures_knew_is_404() -> None:
    """The registry is the source of truth; `fixtures.STATIONS_BY_ID` is retired."""
    response = await _post_to_module_app(_spike("AWS-042"))

    assert response.status_code == 404


async def test_inject_into_a_station_the_stream_is_not_streaming_is_409(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle_dir: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    url, engine = database
    async with _streaming(url, engine, source, bundle_dir, tmp_path) as (client, _):
        response = await client.post(INJECT, json=_spike("AWS-002"))

    assert response.status_code == 409


# ---------------------------------------------------------------------------
# The button works
# ---------------------------------------------------------------------------


async def test_a_spike_lands_on_the_next_streamed_reading_at_its_band_size(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle: ModelBundle,  # noqa: F811
    bundle_dir: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    """§9.1: a gross spike is `SPIKE_K[gross]` times the station's own `sigma_r`."""
    url, engine = database
    next_reading = source["time"][CONTEXT_HOURS + 1]
    expected = source["temperature"][CONTEXT_HOURS + 1] + (
        SPIKE_K[SeverityBand.GROSS] * bundle.scales[STATION]["temperature"]
    )

    async with _streaming(url, engine, source, bundle_dir, tmp_path) as (client, app):
        response = await client.post(INJECT, json=_spike())
        await app.state.runtime.stream.step()

    assert response.status_code == 202
    ack = response.json()
    assert ack["station_id"] == STATION
    assert ack["seed"] == 4242
    assert ack["starts_at"] == next_reading.isoformat().replace("+00:00", "Z")
    assert _stored_temperature(engine, next_reading) == pytest.approx(expected)


async def test_a_calibration_offset_is_acknowledged_as_open_ended(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle_dir: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    """§9.1: the offset is permanent, so the ack must not claim it ends."""
    url, engine = database
    async with _streaming(url, engine, source, bundle_dir, tmp_path) as (client, _):
        response = await client.post(
            INJECT, json=_spike(fault_type="CALIBRATION_OFFSET", severity_band="severe")
        )

    assert response.status_code == 202
    assert response.json()["ends_at"] is None


async def test_duration_minutes_sets_where_a_timed_fault_ends(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle_dir: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    url, engine = database
    async with _streaming(url, engine, source, bundle_dir, tmp_path) as (client, _):
        response = await client.post(INJECT, json=_spike(fault_type="FROZEN", duration_minutes=240))

    ack = response.json()
    starts = source["time"][CONTEXT_HOURS + 1]
    assert ack["ends_at"] == (starts + timedelta(minutes=240)).isoformat().replace("+00:00", "Z")


async def test_two_injections_between_steps_are_told_apart(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle_dir: Path,  # noqa: F811
    tmp_path: Path,
) -> None:
    """`injection_id` is "how to identify it later", in the ack's own words.

    The cursor does not move until the stream steps, so two injections fired
    between steps open at the same reading; with no seed supplied they also
    share the default. An id built from only the seed, the station and the
    start instant therefore names two different faults identically — a
    thermometer spike and a pressure drift come back under one identifier, and
    the two fields that tell them apart are the two the id leaves out.
    """
    url, engine = database
    async with _streaming(url, engine, source, bundle_dir, tmp_path) as (client, _):
        first = await client.post(INJECT, json=_spike(seed=None))
        second = await client.post(
            INJECT, json=_spike(fault_type="DRIFT", variable="pressure", seed=None)
        )

    assert first.status_code == 202
    assert second.status_code == 202
    # The precondition: both opened at the same unsent reading. Without this the
    # assertion below could pass for a reason that has nothing to do with the id.
    assert first.json()["starts_at"] == second.json()["starts_at"]
    assert first.json()["injection_id"] != second.json()["injection_id"]


# ---------------------------------------------------------------------------
# The listing: every scenario FaultLab ships, from the file it ships in
# ---------------------------------------------------------------------------


async def test_the_listing_is_every_scenario_in_the_shipped_definitions() -> None:
    """The button offers what `scenarios.yaml` defines — the suites' own source."""
    transport = httpx.ASGITransport(app=module_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://skyguard.test") as client:
        response = await client.get("/api/v1/faultlab/scenarios")

    listed = [scenario["id"] for scenario in response.json()["scenarios"]]
    assert response.status_code == 200
    assert listed == [scenario.id for scenario in load_scenarios()]


async def test_the_listing_covers_every_fault_type() -> None:
    """§9.1's nine, all of them — a demo button that cannot fire one is a gap."""
    transport = httpx.ASGITransport(app=module_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://skyguard.test") as client:
        response = await client.get("/api/v1/faultlab/scenarios")

    assert {scenario["fault_type"] for scenario in response.json()["scenarios"]} == {
        fault.value for fault in FaultType
    }


# ---------------------------------------------------------------------------
# The simulator side: replayable, forward-only
# ---------------------------------------------------------------------------


@asynccontextmanager
async def _simulator(
    url: str, source: pl.DataFrame, fitted: ModelBundle
) -> AsyncIterator[StreamSimulator]:
    engine = create_async_engine_for(url)
    try:
        yield StreamSimulator(
            source=source, sessions=session_factory(engine), hub=LiveHub(), bundle=fitted
        )
    finally:
        await engine.dispose()


def _noise(simulator: StreamSimulator, seed: int) -> None:
    simulator.inject(
        fault_type=FaultType.NOISE,
        variable=Variable.HUMIDITY,
        severity=SeverityBand.GROSS,
        duration=None,
        seed=seed,
    )


async def test_the_same_injection_with_the_same_seed_faults_identically(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle: ModelBundle,  # noqa: F811
) -> None:
    """§9.2: scenario + seed → byte-identical output — on the live path too."""
    url, _ = database
    async with (
        _simulator(url, source, bundle) as first,
        _simulator(url, source, bundle) as second,
        _simulator(url, source, bundle) as other,
    ):
        _noise(first, 4242)
        _noise(second, 4242)
        _noise(other, 4243)

    assert first.source.equals(second.source)
    assert not first.source.equals(other.source)
    assert not first.source.equals(source)


async def test_an_injection_never_touches_a_reading_already_sent(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle: ModelBundle,  # noqa: F811
) -> None:
    """ADR-0005: what was recorded stays recorded; the fault starts at the cursor."""
    url, _ = database
    async with _simulator(url, source, bundle) as simulator:
        await simulator.prepare()
        await simulator.step()
        sent = simulator.source[: CONTEXT_HOURS + 1]
        simulator.inject(
            fault_type=FaultType.CALIBRATION_OFFSET,
            variable=Variable.PRESSURE,
            severity=SeverityBand.GROSS,
            duration=None,
            seed=1,
        )

    assert simulator.source[: CONTEXT_HOURS + 1].equals(sent)


async def test_an_injection_during_a_step_starts_at_the_next_unsent_reading(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle: ModelBundle,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The button is pressed while a reading is in flight, not between steps.

    `step` reads its row, then awaits ingest; an injection landing in that await
    must not claim the in-flight reading, which has already left unfaulted. It
    did: a gross offset acknowledged as starting at 02:00 first appeared at
    03:00 (BLOCKERS 2026-09-24, finding 4), and FaultLab's latency was timed
    from a reading that was never faulted.
    """
    import app.services.stream as stream_module

    real_ingest = stream_module.ingest
    acks: list[object] = []

    async def ingest_with_a_press_mid_flight(*args: object, **kwargs: object) -> object:
        if not acks:
            acks.append(
                simulator.inject(
                    fault_type=FaultType.CALIBRATION_OFFSET,
                    variable=Variable.TEMPERATURE,
                    severity=SeverityBand.GROSS,
                    duration=None,
                    seed=1,
                )
            )
        return await real_ingest(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(stream_module, "ingest", ingest_with_a_press_mid_flight)

    url, _ = database
    async with _simulator(url, source, bundle) as simulator:
        await simulator.prepare()
        in_flight = simulator.source["time"][CONTEXT_HOURS]
        in_flight_temperature = simulator.source["temperature"][CONTEXT_HOURS]
        await simulator.step()
        next_unsent = simulator.source["time"][CONTEXT_HOURS + 1]

    ack = acks[0]
    assert ack is not None
    assert ack.starts_at == next_unsent  # type: ignore[attr-defined]
    assert ack.starts_at != in_flight  # type: ignore[attr-defined]
    # The in-flight reading was sent as it was, and stays as it was.
    assert simulator.source["temperature"][CONTEXT_HOURS] == in_flight_temperature


async def test_an_exhausted_stream_has_nothing_to_inject_into(
    database: tuple[str, Engine],  # noqa: F811
    source: pl.DataFrame,
    bundle: ModelBundle,  # noqa: F811
) -> None:
    url, _ = database
    async with _simulator(url, source[: CONTEXT_HOURS + 1], bundle) as simulator:
        await simulator.prepare()
        await simulator.step()
        injected = simulator.inject(
            fault_type=FaultType.SPIKE,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.GROSS,
            duration=None,
            seed=1,
        )

    assert injected is None
