"""Tests for §14.3's "+ Extreme-Event Guard" row (`make bench-guard`).

What these pin is the protocol, not the numbers. §11.2 says **both effects must be
reported** -- "a guard that preserves extremes by going blind to faults is
worthless" -- so the runner is required to emit the ungated row beside the guarded
one, for both fusion variants, with `lambda` chosen on `val` and applied to `test`.

The sharpest of these is `test_the_ungated_row_reproduces_the_ablations_full_row`.
The guard runner and the ablation runner fit the same channels on the same clean
record and threshold the same way, so their ungated numbers are the same
measurement taken twice. If they ever disagree, one of the two runners has drifted,
and the guarded row would be measured against a baseline that no longer matches the
frozen table in ADR-0030.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import polars as pl
import pytest

from app.engine.simulator.generator import generate_series

STATION = "AWS-001"
DAYS = 30


def _suite(directory: Path, spikes: list[int]) -> None:
    """One station's suite: the clean record with temperature spikes, labelled."""
    directory.mkdir(parents=True, exist_ok=True)
    observations = generate_series(STATION, days=DAYS, seed=5)
    start = observations["time"][0]
    faulted = observations.with_columns(
        pl.when(pl.int_range(0, pl.len()).is_in(spikes))
        .then(pl.col("temperature") + 15.0)
        .otherwise(pl.col("temperature"))
        .alias("temperature")
    )
    faulted.write_parquet(directory / f"{STATION}.parquet")
    times = [start + dt.timedelta(hours=hour) for hour in spikes]
    pl.DataFrame(
        {
            "station_id": [STATION] * len(spikes),
            "variable": ["temperature"] * len(spikes),
            "fault_type": ["SPIKE"] * len(spikes),
            "severity_band": ["gross"] * len(spikes),
            "t_start": times,
            "t_end": times,
            "injected_magnitude": [15.0] * len(spikes),
            "scenario_id": [f"synthetic-{index}" for index in range(len(spikes))],
            "seed": [1] * len(spikes),
        },
        schema_overrides={
            "t_start": pl.Datetime(time_unit="us", time_zone="UTC"),
            "t_end": pl.Datetime(time_unit="us", time_zone="UTC"),
        },
    ).write_parquet(directory / f"{STATION}.labels.parquet")
    (directory / "HOLDOUT.json").write_text(
        json.dumps(
            [
                {
                    "station_id": STATION,
                    "start": (start + dt.timedelta(hours=300)).isoformat(),
                    "end": (start + dt.timedelta(hours=310)).isoformat(),
                    "reason": "synthetic holdout window",
                }
            ]
        ),
        encoding="utf-8",
    )
    (directory / "SEAL.json").write_text(json.dumps({"digest": "0" * 64}), encoding="utf-8")


@pytest.fixture
def benchmark_tree(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    raw.mkdir()
    generate_series(STATION, days=DAYS, seed=5).write_parquet(raw / f"{STATION}.parquet")
    _suite(tmp_path / "scenarios" / "val", spikes=[400, 470, 540, 610, 680])
    _suite(tmp_path / "scenarios" / "test", spikes=[430, 500, 570, 640, 700])
    (tmp_path / "MANIFEST.json").write_text(json.dumps({"synthetic": True}), encoding="utf-8")
    return tmp_path


def _arguments(tree: Path, scenarios: str = "scenarios") -> list[str]:
    return [
        "--scenarios",
        str(tree / scenarios),
        "--raw",
        str(tree / "raw"),
        "--out",
        str(tree / "results"),
        "--data-manifest",
        str(tree / "MANIFEST.json"),
    ]


def test_it_reports_both_effects_for_both_variants(benchmark_tree: Path) -> None:
    """§11.2's requirement, made structural: no guarded row without its ungated twin."""
    import bench_guard

    assert bench_guard.main(_arguments(benchmark_tree)) == 0

    written = sorted((benchmark_tree / "results").glob("*-guard.json"))
    assert len(written) == 1
    payload = json.loads(written[0].read_text(encoding="utf-8"))

    assert payload["kind"] == "guard"
    assert payload["selection_suite"] == "val"
    assert payload["scoring_suite"] == "test"
    for key in ("git_sha", "seed", "config_hash", "scenario_suite_digest", "hardware"):
        assert key in payload

    for variant in ("fixed", "learned"):
        rows = payload["results"][variant]
        assert set(rows) == {"ungated", "guarded"}
        for row in rows.values():
            assert {"threshold", "pointwise", "event", "extreme_preservation"} <= set(row)


def test_lambda_is_chosen_on_val_and_reported_with_its_floor(benchmark_tree: Path) -> None:
    """A tuned parameter nobody can see is a tuned parameter nobody can check."""
    import bench_guard

    assert bench_guard.main(_arguments(benchmark_tree)) == 0
    payload = json.loads(
        sorted((benchmark_tree / "results").glob("*-guard.json"))[0].read_text(encoding="utf-8")
    )

    for variant in ("fixed", "learned"):
        choice = payload["lambda"][variant]
        assert 0.0 <= choice["lam"] <= 1.0
        assert choice["lam"] in payload["protocol"]["lambda_grid"]
        assert "recall_floor" in choice
        assert "ungated_recall" in choice
        assert choice["recall_retention"] == payload["protocol"]["recall_retention"]


def test_the_guard_never_raises_the_score_on_the_scored_suite(benchmark_tree: Path) -> None:
    """§11.2's promise, checked on real scored rows rather than on a property fixture."""
    import bench_guard

    assert bench_guard.main(_arguments(benchmark_tree)) == 0
    payload = json.loads(
        sorted((benchmark_tree / "results").glob("*-guard.json"))[0].read_text(encoding="utf-8")
    )

    for variant in ("fixed", "learned"):
        rows = payload["results"][variant]
        # Damping can only lower a score, so it can never raise the false-alarm rate.
        ungated_far = rows["ungated"]["false_alarm_rate_per_station_day"]
        guarded_far = rows["guarded"]["false_alarm_rate_per_station_day"]
        assert guarded_far <= ungated_far + 1e-12


def test_the_ungated_row_reproduces_the_ablations_full_row(benchmark_tree: Path) -> None:
    """The same measurement taken twice must agree, or one runner has drifted."""
    import bench_ablation
    import bench_guard

    assert bench_ablation.main(_arguments(benchmark_tree)) == 0
    assert bench_guard.main(_arguments(benchmark_tree)) == 0

    ablation = json.loads(
        sorted((benchmark_tree / "results").glob("*-ablation.json"))[0].read_text(encoding="utf-8")
    )
    guard = json.loads(
        sorted((benchmark_tree / "results").glob("*-guard.json"))[0].read_text(encoding="utf-8")
    )

    for variant in ("fixed", "learned"):
        full = ablation["results"][variant]["full"]
        ungated = guard["results"][variant]["ungated"]
        assert ungated["threshold"] == pytest.approx(full["threshold"])
        assert ungated["pointwise"] == full["pointwise"]
        assert ungated["extreme_preservation"] == full["extreme_preservation"]


def test_a_missing_suite_is_reported_rather_than_traced(benchmark_tree: Path) -> None:
    import bench_guard

    assert bench_guard.main(_arguments(benchmark_tree, scenarios="nowhere")) == 1


def test_both_rows_are_scored_at_one_held_operating_point(benchmark_tree: Path) -> None:
    """ADR-0032: the guard is a correction at an operating point, not a new detector.

    If the guarded row were re-thresholded, the detector could lower the bar until
    everything the guard suppressed came back, and the row would report no effect --
    which is exactly what the guard's first benchmark reported.
    """
    import bench_guard

    assert bench_guard.main(_arguments(benchmark_tree)) == 0
    payload = json.loads(
        sorted((benchmark_tree / "results").glob("*-guard.json"))[0].read_text(encoding="utf-8")
    )

    for variant in ("fixed", "learned"):
        rows = payload["results"][variant]
        assert rows["guarded"]["threshold"] == pytest.approx(rows["ungated"]["threshold"])
        assert payload["lambda"][variant]["threshold"] == pytest.approx(
            rows["ungated"]["threshold"]
        )
