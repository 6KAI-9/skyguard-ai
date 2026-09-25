"""STATE item 10: the ladder and the channel runner score the same hourly grid."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import bench_baselines
import polars as pl

from app.eval.baselines import Rung

UTC = dt.UTC


def test_a_gapped_station_is_scored_on_the_complete_grid(tmp_path: Path) -> None:
    start = dt.datetime(2024, 1, 1, tzinfo=UTC)
    hours = [h for h in range(48) if h not in (10, 11, 12)]  # a three-hour gap
    frame = pl.DataFrame(
        {
            "station_id": ["AWS-001"] * len(hours),
            "time": [start + dt.timedelta(hours=h) for h in hours],
            "temperature": [20.0] * len(hours),
            "pressure": [1010.0] * len(hours),
            "humidity": [60.0] * len(hours),
        }
    )
    frame.write_parquet(tmp_path / "AWS-001.parquet")
    pl.DataFrame(
        schema={
            "station_id": pl.String, "variable": pl.String, "fault_type": pl.String,
            "severity_band": pl.String, "t_start": pl.Datetime("us", "UTC"),
            "t_end": pl.Datetime("us", "UTC"), "injected_magnitude": pl.Float64,
            "scenario_id": pl.String, "seed": pl.Int64,
        }
    ).write_parquet(tmp_path / "AWS-001.labels.parquet")  # fmt: skip
    rows_seen: list[int] = []
    rung = Rung(
        "probe", "Probe", lambda f, seed: rows_seen.append(f.height) or pl.Series([0.0] * f.height)
    )

    bench_baselines._score_suite(tmp_path, ["AWS-001"], rung)

    assert rows_seen == [48]
