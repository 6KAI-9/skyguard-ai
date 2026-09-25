"""Ingest: the route where a reading becomes a verdict and a row of history.

P7.4b. `POST /observations` is the first handler that *writes*, and the first
that has to reconcile two shapes that do not match. §15.1 defines ingest as
"single or batch" — one reading at a time is the normal case for a live stream.
But `services.inference.infer` scores a **frame**: every channel normalises
against fitted per-station state, the rolling library reaches 168 hours back,
and `build_features` refuses a gapped grid outright. A single row carries none
of that.

So the handler reconstructs the window from what is already stored, and the
interesting behaviour is at the edges rather than in the happy path:

**A row with too little history must not come back NORMAL.** This is the trap
the tests below are built around. `services.inference.verdict.verdict_for` maps a null
score to `0.0`, and `severity_for_score(0.0)` is `NORMAL` — so an unscorable row
would serve a well-formed payload asserting the reading is fine, which is
indistinguishable from a row the detector examined and cleared. Nothing would
raise. The decision therefore has to be made *before* `infer` is called, and
these tests pin that.

**The raw row is stored either way.** A reading we cannot score is still data,
and ADR-0005 makes `observations` append-only: it is written once, never
revised, and a re-sent reading collides on TM-16's uniqueness rather than
updating anything.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest
from alembic import command
from alembic.config import Config
from data_acquisition import STATIONS
from fastapi import FastAPI
from sqlalchemy import Engine, text

from app.db.repositories import as_utc
from app.db.repositories.stations import seed_stations
from app.db.session import create_sync_engine
from app.engine.calibration import IsotonicCalibrator
from app.engine.channels.coherence import CoherenceChannel
from app.engine.channels.isolation import IsolationChannel
from app.engine.channels.persistence import PersistenceChannel
from app.engine.channels.statistical import StatisticalChannel
from app.engine.channels.temporal import TemporalChannel
from app.engine.correction import MAX_INTERVAL_WIDTH, MAX_SPREAD, MEASURED_VARIABLES
from app.engine.features import build_features
from app.engine.features.rolling import minimum_samples
from app.engine.fusion import LearnedFusion
from app.engine.guard import ExtremeEventGuard
from app.engine.multivariate import fit_multivariate
from app.engine.simulator.generator import generate_series
from app.eval.baselines import select_threshold
from app.schemas.common import QCFlag
from app.schemas.inference import InferenceVerdict
from app.services.ingest import CONTEXT_HOURS
from app.services.live import Subscription
from app.services.registry import ModelBundle, save_bundle
from main import create_app

BACKEND = Path(__file__).resolve().parents[3]

SEED = 7
STATION = "AWS-001"
DAYS = 60

#: Spikes the fusion is fitted on, one a day, which puts the fixture's base rate
#: in the region FaultLab's suites use (§9.2). A fusion fitted on a handful of
#: positives is barely fitted at all — its intercept dominates and nothing can
#: be concluded through it.
TRAINING_SPIKES = tuple(range(96, 1200, 24))


def _alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def _with_spike(clean: pl.DataFrame, *, at: int, delta: float) -> pl.DataFrame:
    """The clean record with one temperature reading displaced — an obvious fault."""
    values = clean["temperature"].to_list()
    values[at] = values[at] + delta
    return clean.with_columns(pl.Series("temperature", values, dtype=pl.Float64))


@pytest.fixture(scope="module")
def clean() -> pl.DataFrame:
    """The station's clean record. Everything in the bundle is fitted on it."""
    return generate_series(STATION, days=DAYS, seed=SEED)


@pytest.fixture(scope="module")
def bundle(clean: pl.DataFrame) -> ModelBundle:
    """A small but genuinely fitted bundle that can detect *and* correct.

    Fitted rather than stubbed because the unit under test is the wiring around
    `infer`, and a bundle that could not really score would let the wiring pass
    while producing nothing. The operating point is **selected** on the fitted
    scores, never assumed: this fusion's intercept is strongly negative at a
    realistic base rate, so a round number like 0.5 would flag nothing and every
    assertion about alerts would be measuring a constant.
    """
    features = build_features(clean)

    fitted: list[object] = []
    for channel in (
        StatisticalChannel(),
        CoherenceChannel(random_state=SEED),
        PersistenceChannel(),
        IsolationChannel(random_state=SEED),
        TemporalChannel(random_state=SEED),
    ):
        channel.fit(features)
        fitted.append(channel)

    guard = ExtremeEventGuard()
    guard.fit(features)

    training = clean
    for row in TRAINING_SPIKES:
        training = _with_spike(training, at=row, delta=16.0)
    training_features = build_features(training)

    scores = {
        channel.channel: channel.score(training_features).score  # type: ignore[attr-defined]
        for channel in fitted
    }
    truth = pl.Series(
        "truth", [index in set(TRAINING_SPIKES) for index in range(training_features.height)]
    )

    # Fused over the channels this bundle fitted: a five-channel bundle is a valid one
    # (Channel F unenabled, ADR-0088 §4), and serving must honour whichever it holds.
    fusion = LearnedFusion(channels=tuple(c.channel for c in fitted))  # type: ignore[attr-defined]
    fusion.fit(scores, truth)

    fused = fusion.score(scores)
    threshold = select_threshold(fused, truth)

    calibrator = IsotonicCalibrator()
    calibrator.fit(fused, truth)

    scales = {"temperature": 0.6, "pressure": 0.3, "humidity": 3.0, "vapour_pressure": 0.9}

    return ModelBundle(
        version="test-ingest-bundle",
        stations={STATION: tuple(fitted)},  # type: ignore[arg-type]
        guards={STATION: guard},
        scales={STATION: scales},
        fusion=fusion,
        calibrator=calibrator,
        threshold=threshold,
        guard_lambda=0.35,
        multivariate={STATION: {v: fit_multivariate(clean, v) for v in MEASURED_VARIABLES}},
        correction=_correction_parameters(),
        histories={STATION: clean},
    )


def _correction_parameters() -> dict[str, dict[str, object]]:
    """§13.1's weights and §13.2's gate, in the shape the corrector reads.

    Derived on `val` by `bench_correction` in the shipping runner (ADR-0052).
    Here they are plain numbers: this file is about whether ingest *wires* the
    corrector, not about whether the corrector is well calibrated, which
    `bench_correction` measures and `test_bench_correction.py` pins.
    """
    return {
        variable: {
            "weights": {"temporal": 0.4, "local": 0.3, "multivariate": 0.3},
            "residual_quantiles": [-1.0, 1.0],
            "tau_spread": MAX_SPREAD[variable],
            "tau_width": MAX_INTERVAL_WIDTH[variable],
        }
        for variable in MEASURED_VARIABLES
    }


@pytest.fixture(scope="module")
def bundle_dir(bundle: ModelBundle, tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("ingest-bundle")
    save_bundle(directory, bundle)
    return directory


@pytest.fixture
def database(tmp_path: Path) -> Iterator[tuple[str, Engine]]:
    """A migrated, seeded database with no observations in it yet."""
    path = tmp_path / "ingest.db"
    sync_url = f"sqlite:///{path.as_posix()}"
    command.upgrade(_alembic_config(sync_url), "head")

    engine = create_sync_engine(sync_url)
    seed_stations(engine, STATIONS)
    yield f"sqlite+aiosqlite:///{path.as_posix()}", engine
    engine.dispose()


def _store_history(engine: Engine, frame: pl.DataFrame) -> None:
    """Put a clean record into `observations`, as a backfill would have."""
    rows = [
        {
            "station": STATION,
            "at": row["time"],
            "t": row["temperature"],
            "p": row["pressure"],
            "rh": row["humidity"],
        }
        for row in frame.iter_rows(named=True)
    ]
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO observations (station_id, observed_at, temperature_c, "
                "pressure_hpa, pressure_reference, relative_humidity_pct, source) "
                "VALUES (:station, :at, :t, :p, 'MSL', :rh, 'test')"
            ),
            rows,
        )


@asynccontextmanager
async def _serving(database_url: str, model_dir: Path) -> AsyncIterator[httpx.AsyncClient]:
    async with _serving_app(database_url, model_dir) as (client, _):
        yield client


@asynccontextmanager
async def _serving_app(
    database_url: str, model_dir: Path
) -> AsyncIterator[tuple[httpx.AsyncClient, FastAPI]]:
    """As `_serving`, and the app too — for a test that listens on its live hub."""
    app = create_app(database_url=database_url, model_dir=model_dir)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://skyguard.test") as c:
            yield c, app


def _payload(row: dict[str, object]) -> dict[str, object]:
    return {
        "station_id": STATION,
        "observed_at": row["time"].isoformat(),  # type: ignore[union-attr]
        "temperature_c": row["temperature"],
        "pressure_hpa": row["pressure"],
        "relative_humidity_pct": row["humidity"],
        "pressure_reference": "MSL",
        "source": "simulator",
    }


# ---------------------------------------------------------------------------
# The happy path: a reading becomes a verdict, and both are written down
# ---------------------------------------------------------------------------


async def test_an_ingested_reading_comes_back_with_a_verdict(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    url, engine = database
    _store_history(engine, clean[:-1])
    arriving = clean[-1].to_dicts()[0]

    async with _serving(url, bundle_dir) as client:
        response = await client.post(
            "/api/v1/observations", json={"observations": [_payload(arriving)]}
        )

    assert response.status_code == 202
    body = response.json()
    assert body["accepted"] == 1
    assert body["rejected"] == []

    verdict = InferenceVerdict.model_validate(body["verdicts"][0])
    assert verdict.station_id == STATION
    assert verdict.timestamp == arriving["time"]


async def test_an_impossible_humidity_is_scored_and_flagged_rather_than_refused(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """A broken hygrometer can report 118 %; that reading is the fault, not bad input.

    Temperature and pressure were never bounded at the API -- §10.1's Layer 0
    flags them -- but humidity was, so a gross humidity fault was answered with a
    422, never stored and never scored. FaultLab's gross humidity offset produces
    exactly such a reading, and the stream simulator died on it (BLOCKERS
    2026-09-24 follow-up). The benchmark suites hold over a thousand of them and
    the detector was measured on every one.
    """
    url, engine = database
    _store_history(engine, clean[:-1])
    arriving = {**clean[-1].to_dicts()[0], "humidity": 118.7}

    async with _serving(url, bundle_dir) as client:
        response = await client.post(
            "/api/v1/observations", json={"observations": [_payload(arriving)]}
        )

    assert response.status_code == 202
    body = response.json()
    assert body["accepted"] == 1
    verdict = InferenceVerdict.model_validate(body["verdicts"][0])
    assert verdict.observed.humidity == 118.7
    assert verdict.qc_flags.humidity is QCFlag.ERRONEOUS
    # A dew point for a humidity above saturation does not exist. Null says so;
    # any number here would be the physics module extrapolating past its domain.
    assert verdict.derived.dew_point is None
    assert verdict.derived.vapour_pressure is None


async def test_the_raw_reading_is_persisted_exactly_as_sent(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """ADR-0005: the row a station sent is the row that is stored."""
    url, engine = database
    _store_history(engine, clean[:-1])
    arriving = clean[-1].to_dicts()[0]

    async with _serving(url, bundle_dir) as client:
        await client.post("/api/v1/observations", json={"observations": [_payload(arriving)]})

    with engine.connect() as conn:
        stored = conn.execute(
            text(
                "SELECT temperature_c, pressure_hpa, relative_humidity_pct, source "
                "FROM observations WHERE station_id = :s AND observed_at = :at"
            ),
            {"s": STATION, "at": arriving["time"]},
        ).one()

    assert stored.temperature_c == pytest.approx(arriving["temperature"])
    assert stored.pressure_hpa == pytest.approx(arriving["pressure"])
    assert stored.relative_humidity_pct == pytest.approx(arriving["humidity"])
    assert stored.source == "simulator"


async def test_the_verdict_is_persisted_and_reconstructs_exactly(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """P7.3 built `inference_verdicts` for this. It is first written here."""
    url, engine = database
    _store_history(engine, clean[:-1])
    arriving = clean[-1].to_dicts()[0]

    async with _serving(url, bundle_dir) as client:
        response = await client.post(
            "/api/v1/observations", json={"observations": [_payload(arriving)]}
        )

    served = InferenceVerdict.model_validate(response.json()["verdicts"][0])

    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT model_version, anomaly_score, severity, payload "
                "FROM inference_verdicts WHERE station_id = :s"
            ),
            {"s": STATION},
        ).one()

    assert row.model_version == "test-ingest-bundle"
    assert row.severity == served.anomaly.severity.value
    assert row.anomaly_score == pytest.approx(served.anomaly.score)
    assert InferenceVerdict.model_validate_json(row.payload) == served


async def test_a_batch_comes_back_in_the_order_it_was_sent(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """The caller joins verdicts back onto what it submitted by position."""
    url, engine = database
    _store_history(engine, clean[:-3])
    arriving = clean[-3:].to_dicts()

    async with _serving(url, bundle_dir) as client:
        response = await client.post(
            "/api/v1/observations",
            json={"observations": [_payload(row) for row in arriving]},
        )

    verdicts = [InferenceVerdict.model_validate(v) for v in response.json()["verdicts"]]

    assert response.json()["accepted"] == 3
    assert [v.timestamp for v in verdicts] == [row["time"] for row in arriving]


# ---------------------------------------------------------------------------
# The edge the whole design turns on: too little history
# ---------------------------------------------------------------------------


async def test_a_reading_with_no_history_is_not_reported_as_normal(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """The trap this route exists to avoid.

    An unscorable row scored anyway would come back `score=0.0`,
    `severity=NORMAL` — a confident statement that the reading is fine, built
    from no evidence at all, and indistinguishable from a real clean verdict.
    It must be refused instead.
    """
    url, _ = database
    arriving = clean[-1].to_dicts()[0]

    async with _serving(url, bundle_dir) as client:
        response = await client.post(
            "/api/v1/observations", json={"observations": [_payload(arriving)]}
        )

    body = response.json()

    assert body["verdicts"] == [], "no verdict may be invented from no history"
    assert len(body["rejected"]) == 1
    assert "history" in body["rejected"][0]["reason"].lower()


async def test_a_reading_with_too_little_history_is_still_stored(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """Refusing to *score* is not refusing to *keep*. The reading is data."""
    url, engine = database
    arriving = clean[-1].to_dicts()[0]

    async with _serving(url, bundle_dir) as client:
        await client.post("/api/v1/observations", json={"observations": [_payload(arriving)]})

    with engine.connect() as conn:
        count = conn.execute(
            text("SELECT count(*) FROM observations WHERE station_id = :s"), {"s": STATION}
        ).scalar_one()

    assert count == 1


async def test_a_sparse_window_is_refused_even_though_the_record_reaches_back(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """Reaching back far enough is not the same as having anything in between.

    This is the second way to arrive at the verdict decision 2 exists to
    prevent, and the first version of this module had it. `earliest_observation`
    proves only where the record *starts*: a station that reported once sixty
    days ago and then went quiet passes it. `on_regular_hourly_grid` then fills
    the whole context window with null rows, every channel still scores, the
    fused score comes back near zero and the reading is reported NORMAL.

    Measured before it was fixed: three reported hours in a 169-hour window
    returned `202 accepted=1 rejected=[] severity=NORMAL`.
    """
    url, engine = database
    # Starts sixty days back -- clears the reach check -- but holds almost
    # nothing: one ancient row and the two hours before the arriving reading.
    _store_history(engine, pl.concat([clean[:1], clean[-3:-1]]))
    arriving = clean[-1].to_dicts()[0]

    async with _serving(url, bundle_dir) as client:
        response = await client.post(
            "/api/v1/observations", json={"observations": [_payload(arriving)]}
        )

    body = response.json()
    assert body["verdicts"] == []
    assert body["accepted"] == 0
    assert len(body["rejected"]) == 1
    reason = body["rejected"][0]["reason"]
    assert reason.startswith("stored, but not scored")
    assert "too sparse" in reason


async def test_the_sparsity_floor_is_the_librarys_own_coverage_rule(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """The floor is §10.3's `MINIMUM_WINDOW_COVERAGE`, not a number chosen here.

    Pinned the same way `CONTEXT_HOURS` is: a window one reported hour below the
    library's floor is refused and one at the floor is scored. If §10.3 changes
    its coverage rule, ingest follows it or this fails.
    """
    url, engine = database
    arriving = clean[-1].to_dicts()[0]

    span = CONTEXT_HOURS + 1
    required = minimum_samples(span)

    # Every case here keeps the window's oldest hour, so the reach check passes
    # and the sparsity check is the only thing that can refuse. The arriving row
    # is stored before scoring, so it counts toward the window too.
    within = clean[-span:-1]

    def _covering(rows: int) -> pl.DataFrame:
        return pl.concat([within[:1], within[-(rows - 1) :]])

    _store_history(engine, _covering(required - 2))

    async with _serving(url, bundle_dir) as client:
        short = await client.post(
            "/api/v1/observations", json={"observations": [_payload(arriving)]}
        )

    body = short.json()
    assert body["accepted"] == 0
    reason = body["rejected"][0]["reason"]
    assert "too sparse" in reason
    assert f"{required} are needed" in reason


async def test_a_window_at_the_coverage_floor_is_scored(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """The other side of the floor, without which it is only a refusal.

    One reported hour more than the test above, and the same reading is scored.
    That is what makes `MINIMUM_WINDOW_COVERAGE` a threshold rather than a
    direction, and it is the half that would fail if the check were quietly
    tightened into "the window must be complete" -- which would refuse most real
    stations, one of the nine vendored ones included.
    """
    url, engine = database
    arriving = clean[-1].to_dicts()[0]

    span = CONTEXT_HOURS + 1
    required = minimum_samples(span)
    within = clean[-span:-1]

    _store_history(engine, pl.concat([within[:1], within[-(required - 2) :]]))

    async with _serving(url, bundle_dir) as client:
        response = await client.post(
            "/api/v1/observations", json={"observations": [_payload(arriving)]}
        )

    body = response.json()
    assert body["rejected"] == []
    assert body["accepted"] == 1


async def test_the_history_requirement_is_the_librarys_own_longest_reach(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """One hour short of the requirement is refused.

    The boundary is asserted rather than the comfortable middle, because a
    threshold nobody tests at its edge is a threshold that can be off by any
    amount and still look right.
    """
    url, engine = database
    arriving = clean[-1].to_dicts()[0]

    short = clean.filter(pl.col("time") > arriving["time"] - timedelta(hours=CONTEXT_HOURS)).head(
        -1
    )
    _store_history(engine, short)

    async with _serving(url, bundle_dir) as client:
        response = await client.post(
            "/api/v1/observations", json={"observations": [_payload(arriving)]}
        )

    assert response.json()["verdicts"] == []
    assert len(response.json()["rejected"]) == 1


# ---------------------------------------------------------------------------
# Alerts, and the rule that decides one
# ---------------------------------------------------------------------------


async def test_an_alert_is_raised_for_a_flagged_reading_and_points_at_its_verdict(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path, bundle: ModelBundle
) -> None:
    """An alert is a row the detector flagged at its measured operating point —
    not a row whose severity band merely looks interesting (ADR-0051)."""
    url, engine = database
    _store_history(engine, clean[:-1])

    spiked = _with_spike(clean, at=clean.height - 1, delta=20.0)
    arriving = spiked[-1].to_dicts()[0]

    async with _serving(url, bundle_dir) as client:
        response = await client.post(
            "/api/v1/observations", json={"observations": [_payload(arriving)]}
        )

    verdict = InferenceVerdict.model_validate(response.json()["verdicts"][0])

    with engine.connect() as conn:
        alerts = conn.execute(
            text("SELECT id, verdict_id, severity, anomaly_score FROM alerts")
        ).all()
        verdict_ids = [row[0] for row in conn.execute(text("SELECT id FROM inference_verdicts"))]

    assert verdict.anomaly.score >= (bundle.threshold or 0.0), (
        "fixture assumption: the injected spike must actually be flagged"
    )
    assert len(alerts) == 1
    assert alerts[0].verdict_id in verdict_ids
    assert alerts[0].severity == verdict.anomaly.severity.value


async def test_a_run_of_flagged_readings_is_one_alert_raised_at_the_first(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path, bundle: ModelBundle
) -> None:
    """P7.5 (ADR-0062): ingest hands flags to alerting, in the order they were observed.

    Two spikes on one variable with one clean reading between them are one fault
    episode: a single clean verdict is short of `CLEAN_VERDICTS_TO_CLOSE`. The
    readings are submitted **newest first** — alerting counts what follows a
    flag, so it must run in observed order, and the alert must be raised at the
    earlier spike.
    """
    url, engine = database
    _store_history(engine, clean[:-3])

    spiked = _with_spike(
        _with_spike(clean, at=clean.height - 3, delta=20.0), at=clean.height - 1, delta=20.0
    )
    arriving = spiked[-3:].to_dicts()

    async with _serving(url, bundle_dir) as client:
        response = await client.post(
            "/api/v1/observations",
            json={"observations": [_payload(row) for row in reversed(arriving)]},
        )

    verdicts = {
        v.timestamp: v
        for v in (InferenceVerdict.model_validate(raw) for raw in response.json()["verdicts"])
    }
    spikes = [verdicts[arriving[0]["time"]], verdicts[arriving[2]["time"]]]
    assert all(v.anomaly.score >= (bundle.threshold or 0.0) for v in spikes), (
        "fixture assumption: both injected spikes must be flagged"
    )
    assert spikes[0].root_cause.faulty_variable == spikes[1].root_cause.faulty_variable, (
        "fixture assumption: both spikes must be attributed to the same variable"
    )

    with engine.connect() as conn:
        alerts = conn.execute(text("SELECT raised_at FROM alerts")).all()

    assert len(alerts) == 1
    assert as_utc(alerts[0].raised_at) == arriving[0]["time"]


async def test_a_clean_reading_raises_no_alert(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """The false-alarm side of the same rule. A quiet network stays quiet."""
    url, engine = database
    _store_history(engine, clean[:-1])

    async with _serving(url, bundle_dir) as client:
        await client.post(
            "/api/v1/observations",
            json={"observations": [_payload(clean[-1].to_dicts()[0])]},
        )

    with engine.connect() as conn:
        alerts = conn.execute(text("SELECT count(*) FROM alerts")).scalar_one()
        verdicts = conn.execute(text("SELECT count(*) FROM inference_verdicts")).scalar_one()

    assert verdicts == 1, "the verdict is recorded whether or not it alerts"
    assert alerts == 0


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------


async def test_a_resent_reading_is_rejected_rather_than_applied_twice(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """TM-16 and ADR-0005 together: one station, one instant, one reading, and
    no UPDATE path that could revise it."""
    url, engine = database
    _store_history(engine, clean[:-1])
    arriving = clean[-1].to_dicts()[0]

    async with _serving(url, bundle_dir) as client:
        first = await client.post(
            "/api/v1/observations", json={"observations": [_payload(arriving)]}
        )
        again = await client.post(
            "/api/v1/observations", json={"observations": [_payload(arriving)]}
        )

    with engine.connect() as conn:
        stored = conn.execute(
            text("SELECT count(*) FROM observations WHERE observed_at = :at"),
            {"at": arriving["time"]},
        ).scalar_one()

    assert first.json()["accepted"] == 1
    assert again.json()["accepted"] == 0
    assert len(again.json()["rejected"]) == 1
    assert stored == 1


async def test_an_unknown_station_is_refused_with_its_name(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """A station absent from the registry cannot be stored — the foreign key
    would refuse it — and guessing which station was meant is worse."""
    url, _ = database
    arriving = _payload(clean[-1].to_dicts()[0]) | {"station_id": "AWS-999"}

    async with _serving(url, bundle_dir) as client:
        response = await client.post("/api/v1/observations", json={"observations": [arriving]})

    rejected = response.json()["rejected"]

    assert response.json()["accepted"] == 0
    assert len(rejected) == 1
    assert rejected[0]["station_id"] == "AWS-999"


async def test_a_station_the_bundle_cannot_score_is_refused_not_guessed(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """§10.5: every channel is fitted per station, so scoring one station against
    another's reference produces numbers that look ordinary and mean nothing.

    The bundle here holds AWS-001 only. AWS-002 is a real, registered station
    with a real reading — and must still be refused a verdict.
    """
    url, engine = database

    other = generate_series("AWS-002", days=DAYS, seed=SEED)
    rows = [
        {
            "station": "AWS-002",
            "at": row["time"],
            "t": row["temperature"],
            "p": row["pressure"],
            "rh": row["humidity"],
        }
        for row in other[:-1].iter_rows(named=True)
    ]
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO observations (station_id, observed_at, temperature_c, "
                "pressure_hpa, pressure_reference, relative_humidity_pct, source) "
                "VALUES (:station, :at, :t, :p, 'MSL', :rh, 'test')"
            ),
            rows,
        )

    arriving = _payload(other[-1].to_dicts()[0]) | {"station_id": "AWS-002"}

    async with _serving(url, bundle_dir) as client:
        response = await client.post("/api/v1/observations", json={"observations": [arriving]})

    assert response.json()["verdicts"] == []
    assert len(response.json()["rejected"]) == 1


async def test_ingest_refuses_outright_when_no_bundle_is_loaded(
    database: tuple[str, Engine], clean: pl.DataFrame, tmp_path: Path
) -> None:
    """With no model there is no verdict to give, and 202-with-nothing would
    look like success. Readiness already reports this state; the route must not
    contradict it."""
    url, engine = database
    _store_history(engine, clean[:-1])

    async with _serving(url, tmp_path / "no-bundle-here") as client:
        response = await client.post(
            "/api/v1/observations",
            json={"observations": [_payload(clean[-1].to_dicts()[0])]},
        )

    assert response.status_code == 503


async def test_a_naive_timestamp_is_refused_at_the_boundary(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """§6.5. Rejecting here means a readable 422 rather than a stack trace from
    `sqlite3.register_adapter` deeper in."""
    url, _ = database
    arriving = _payload(clean[-1].to_dicts()[0]) | {"observed_at": "2026-09-20T09:30:00"}

    async with _serving(url, bundle_dir) as client:
        response = await client.post("/api/v1/observations", json={"observations": [arriving]})

    assert response.status_code == 422


def test_the_context_requirement_is_derived_not_invented() -> None:
    """`CONTEXT_HOURS` must come from the feature library, not from a guess.

    If someone adds a 336-hour rolling window, the window ingest loads has to
    grow with it or every verdict near the edge quietly loses a feature. Reading
    it from the library is what makes that automatic.
    """
    from app.engine.features.rolling import ROLLING_WINDOWS_HOURS
    from app.engine.features.temporal import LAG_HOURS

    assert max(ROLLING_WINDOWS_HOURS) <= CONTEXT_HOURS
    assert max(LAG_HOURS) <= CONTEXT_HOURS


# ---------------------------------------------------------------------------
# §12.3's health is written down beside the verdict (P7.4c-2)
# ---------------------------------------------------------------------------


def _health_rows(engine: Engine) -> list[object]:
    with engine.connect() as conn:
        return list(
            conn.execute(
                text(
                    "SELECT variable, computed_at, health, degradation_risk, penalties "
                    "FROM sensor_health WHERE station_id = :s ORDER BY variable"
                ),
                {"s": STATION},
            )
        )


async def test_a_scored_reading_writes_health_for_every_measured_variable(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """The station list, detail and health routes read this table; it needs a writer.

    Stamped with the reading's own instant: the report describes the window
    that ends there, and the demo runs on vendored historical data (§3), so a
    wall-clock stamp would place every point in the wrong week.
    """
    url, engine = database
    _store_history(engine, clean[:-1])
    arriving = clean[-1].to_dicts()[0]

    async with _serving(url, bundle_dir) as client:
        await client.post("/api/v1/observations", json={"observations": [_payload(arriving)]})

    rows = _health_rows(engine)

    assert [row.variable for row in rows] == ["humidity", "pressure", "temperature"]  # type: ignore[attr-defined]
    for row in rows:
        assert as_utc(row.computed_at) == arriving["time"]  # type: ignore[attr-defined]
        assert 0 <= row.health <= 100  # type: ignore[attr-defined]
        assert row.degradation_risk in {"LOW", "MEDIUM", "HIGH"}  # type: ignore[attr-defined]


async def test_a_batch_writes_one_health_point_per_variable_at_its_last_reading(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """Health is a property of the scored window, not of each row in it.

    `infer` computes one report per variable over the whole window, so writing
    it once per row would store the same point three times under three
    timestamps -- and the drift slope later fitted across the series would be
    fitted across copies.
    """
    url, engine = database
    _store_history(engine, clean[:-3])
    arriving = clean[-3:].to_dicts()

    async with _serving(url, bundle_dir) as client:
        await client.post(
            "/api/v1/observations", json={"observations": [_payload(row) for row in arriving]}
        )

    rows = _health_rows(engine)

    assert len(rows) == 3
    assert all(as_utc(row.computed_at) == arriving[-1]["time"] for row in rows)  # type: ignore[attr-defined]


async def test_a_refused_reading_writes_no_health(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """No health from no evidence. An empty table must mean "not assessed".

    If a refused row still wrote a report, `assess` would be run over a window
    it was never given, and a quiet station would acquire a confident 100.
    """
    url, engine = database
    arriving = clean[-1].to_dicts()[0]

    async with _serving(url, bundle_dir) as client:
        response = await client.post(
            "/api/v1/observations", json={"observations": [_payload(arriving)]}
        )

    assert len(response.json()["rejected"]) == 1
    assert _health_rows(engine) == []


# ---------------------------------------------------------------------------
# What ingest committed is published live (P7.6a, ADR-0063)
# ---------------------------------------------------------------------------


def _published(subscription: Subscription) -> list[dict[str, object]]:
    frames = []
    while not subscription.queue.empty():
        frames.append(json.loads(subscription.queue.get_nowait()))
    return frames


async def test_a_scored_reading_is_published_as_a_verdict_frame(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    url, engine = database
    _store_history(engine, clean[:-1])
    arriving = clean[-1].to_dicts()[0]

    async with _serving_app(url, bundle_dir) as (client, app):
        subscription = app.state.runtime.live.subscribe()
        await client.post("/api/v1/observations", json={"observations": [_payload(arriving)]})

    frames = _published(subscription)
    assert [frame["kind"] for frame in frames] == ["verdict"]
    verdict = InferenceVerdict.model_validate(frames[0]["verdict"])
    assert verdict.timestamp == arriving["time"]


async def test_a_raised_alert_is_published_after_its_verdict(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    url, engine = database
    _store_history(engine, clean[:-1])
    arriving = _with_spike(clean, at=clean.height - 1, delta=20.0)[-1].to_dicts()[0]

    async with _serving_app(url, bundle_dir) as (client, app):
        subscription = app.state.runtime.live.subscribe()
        await client.post("/api/v1/observations", json={"observations": [_payload(arriving)]})

    with engine.connect() as conn:
        alert_id = conn.execute(text("SELECT id FROM alerts")).scalar_one()

    frames = _published(subscription)
    assert [frame["kind"] for frame in frames] == ["verdict", "alert"]
    assert frames[1]["alert"]["id"] == alert_id  # type: ignore[index]


async def test_a_refused_reading_publishes_nothing(
    database: tuple[str, Engine], clean: pl.DataFrame, bundle_dir: Path
) -> None:
    """Nothing was said, so nothing is broadcast — not even a NORMAL."""
    url, _ = database
    arriving = clean[-1].to_dicts()[0]

    async with _serving_app(url, bundle_dir) as (client, app):
        subscription = app.state.runtime.live.subscribe()
        await client.post("/api/v1/observations", json={"observations": [_payload(arriving)]})

    assert _published(subscription) == []
