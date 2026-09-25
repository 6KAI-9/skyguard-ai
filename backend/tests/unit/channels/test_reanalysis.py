"""ADR-0088 §2: Channel F sees a pressure step against ERA5, and is silent without one."""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl
import pytest

from app.engine.channels.reanalysis import ReanalysisChannel
from app.engine.features import REFERENCE_COLUMN
from app.schemas.common import EvidenceChannel

UTC = dt.UTC
HOURS = 24 * 60


def _frame(offset_from: int | None = None, offset: float = 0.0, seed: int = 7) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    era5 = 1010.0 + 3.0 * np.sin(np.arange(HOURS) * 2 * np.pi / 12)
    pressure = era5 + 0.4 + rng.normal(0.0, 0.8, HOURS)
    if offset_from is not None:
        pressure[offset_from:] += offset
    start = dt.datetime(2024, 1, 1, tzinfo=UTC)
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * HOURS,
            "time": [start + dt.timedelta(hours=h) for h in range(HOURS)],
            "pressure": pressure,
            REFERENCE_COLUMN: era5,
        }
    )


def _fitted() -> ReanalysisChannel:
    channel = ReanalysisChannel()
    channel.fit(_frame())
    return channel


def test_it_names_itself_in_the_contract_vocabulary() -> None:
    assert ReanalysisChannel().channel is EvidenceChannel.REANALYSIS


def test_a_step_offset_raises_the_score_past_the_clean_edge_within_a_day() -> None:
    output = _fitted().score(_frame(offset_from=HOURS // 2, offset=4.0, seed=8))
    before = output.score[HOURS // 2 - 48 : HOURS // 2].max()
    after = output.score[HOURS // 2 + 24 :].min()

    assert before < 0.5 < after


def test_the_evidence_is_the_signed_offset_in_hpa() -> None:
    output = _fitted().score(_frame(offset_from=HOURS // 2, offset=4.0, seed=8))

    assert output.evidence["reanalysis_offset_hpa"][-1] == pytest.approx(4.0, abs=0.8)


def test_without_a_reference_it_is_silent_not_zero() -> None:
    frame = _frame().with_columns(pl.lit(None, dtype=pl.Float64).alias(REFERENCE_COLUMN))

    assert _fitted().score(frame).score.null_count() == HOURS


def test_a_score_depends_only_on_the_past() -> None:
    frame = _frame(seed=9)
    changed = frame.with_columns(
        pl.when(pl.int_range(HOURS) > 1000)
        .then(pl.col("pressure") + 50)
        .otherwise(pl.col("pressure"))
    )
    channel = _fitted()

    assert (
        channel.score(frame).score[:1001].to_list() == channel.score(changed).score[:1001].to_list()
    )


def test_scoring_before_fitting_is_an_error() -> None:
    with pytest.raises(RuntimeError, match="fit"):
        ReanalysisChannel().score(_frame())
