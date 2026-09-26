"""ADR-0088: serving joins each station's ERA5 reference, and is silent without one.

A synthetic station whose "ERA5" is its own true pressure plus small noise, so the
reference agrees with a healthy sensor the way the real one does (DATASET_CARD).
A calibration offset injected into the live window is then exactly what Channel F
exists to see; removing the reference must leave every row answered, F silent.
"""

from __future__ import annotations

import dataclasses

import numpy as np
import polars as pl
import pytest

from app.engine.channels import (
    CoherenceChannel,
    IsolationChannel,
    PersistenceChannel,
    ReanalysisChannel,
    StatisticalChannel,
    TemporalChannel,
)
from app.engine.features import REFERENCE_COLUMN, build_features, with_reanalysis
from app.engine.fusion import LearnedFusion
from app.engine.guard import ExtremeEventGuard
from app.engine.simulator.generator import generate_series
from app.eval.baselines import select_threshold
from app.schemas.common import EvidenceChannel
from app.services.inference import detect
from app.services.registry import ModelBundle

SEED = 11
STATION = "AWS-001"
DAYS = 60
OFFSET_FROM = 1000
OFFSET_HPA = 6.0
F = EvidenceChannel.REANALYSIS


@pytest.fixture(scope="module")
def clean() -> pl.DataFrame:
    return generate_series(STATION, days=DAYS, seed=SEED)


@pytest.fixture(scope="module")
def reference(clean: pl.DataFrame) -> pl.DataFrame:
    noise = np.random.default_rng(SEED).normal(0.0, 0.5, clean.height)
    return clean.select("time", (pl.col("pressure") + noise).alias(REFERENCE_COLUMN))


def _offset(frame: pl.DataFrame) -> pl.DataFrame:
    return frame.with_columns(
        pl.when(pl.int_range(pl.len()) >= OFFSET_FROM)
        .then(pl.col("pressure") + OFFSET_HPA)
        .otherwise(pl.col("pressure"))
        .alias("pressure")
    )


def _bundle(
    clean: pl.DataFrame, reference: pl.DataFrame, fused: tuple[EvidenceChannel, ...]
) -> ModelBundle:
    features = with_reanalysis(build_features(clean), reference)
    channels = (
        StatisticalChannel(),
        CoherenceChannel(random_state=SEED),
        PersistenceChannel(),
        IsolationChannel(random_state=SEED),
        TemporalChannel(random_state=SEED),
        ReanalysisChannel(),
    )
    for channel in channels:
        channel.fit(features)
    guard = ExtremeEventGuard()
    guard.fit(features)

    training = with_reanalysis(build_features(_offset(clean)), reference)
    scores = {c.channel: c.score(training).score for c in channels}
    truth = pl.Series("truth", [row >= OFFSET_FROM for row in range(training.height)])
    fusion = LearnedFusion(channels=fused)
    fusion.fit(scores, truth)
    return ModelBundle(
        version="test-reanalysis-bundle",
        stations={STATION: channels},  # type: ignore[dict-item]
        guards={STATION: guard},
        scales={
            STATION: {"temperature": 0.6, "pressure": 0.3, "humidity": 3.0, "vapour_pressure": 0.9}
        },
        fusion=fusion,
        threshold=select_threshold(fusion.score(scores), truth),
        guard_lambda=0.35,
        histories={STATION: clean},
        references={STATION: reference},
    )


@pytest.fixture(scope="module")
def bundle(clean: pl.DataFrame, reference: pl.DataFrame) -> ModelBundle:
    return _bundle(clean, reference, tuple(EvidenceChannel))


def test_with_a_reference_channel_f_speaks_and_sees_the_offset(
    bundle: ModelBundle, clean: pl.DataFrame
) -> None:
    detections = detect(_offset(clean), station_id=STATION, bundle=bundle)
    before = detections[OFFSET_FROM - 100].evidence[F]
    after = detections[OFFSET_FROM + 100].evidence[F]

    assert before is not None and before < 0.5
    assert after is not None and after > 0.5


def test_without_a_reference_every_row_is_answered_and_f_is_silent(
    bundle: ModelBundle, clean: pl.DataFrame
) -> None:
    unreferenced = dataclasses.replace(bundle, references={})

    detections = detect(_offset(clean), station_id=STATION, bundle=unreferenced)

    assert len(detections) == clean.height
    assert all(d.evidence[F] is None for d in detections)


def test_a_verdict_channel_f_leads_states_the_offset_in_hpa(
    clean: pl.DataFrame, reference: pl.DataFrame
) -> None:
    led_by_f = _bundle(clean, reference, (F,))

    detections = detect(_offset(clean), station_id=STATION, bundle=led_by_f)

    flagged = [d for d in detections[OFFSET_FROM + 48 :] if d.flagged]
    assert flagged, "an offset this size must be flagged by a fusion of Channel F alone"
    assert "hPa from the ERA5 reanalysis" in flagged[0].narrative


def test_a_bundle_pickled_before_references_existed_still_serves() -> None:
    """The committed bundle (ADR-0086) predates `references`; it must load and score.

    Unpickling does not run dataclass defaults, so without this a field added to
    `ModelBundle` would crash serving on the very bundle the demo ships.
    """
    from pathlib import Path

    from app.services.registry import load_bundle

    root = Path(__file__).resolve().parents[3]
    shipped = load_bundle(root / "models" / "current")
    window = pl.read_parquet(root / "data" / "demo" / "AWS-001-2024.parquet").head(200)

    detections = detect(window, station_id=STATION, bundle=shipped)

    assert shipped.references == {}
    assert len(detections) == window.height
