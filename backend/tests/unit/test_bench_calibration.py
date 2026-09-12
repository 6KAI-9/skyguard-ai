"""Tests for §11.1's calibration row (`make bench-calibration`, ADR-0034).

The protocol, not the numbers. The one that carries the most weight is
`test_the_fixed_variant_is_the_zero_optimism_control`: the fixed weights are fitted on
nothing, so their out-of-fold and in-sample scores are identical *by construction* and
the measured optimism must be exactly zero. If it ever is not, the cross-fitting has a
bug — and without this control a nonzero optimism on the learned variant could be an
artefact of the folding rather than a property of the fusion's fit.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import bench_calibration
import polars as pl
import pytest

from app.engine.simulator.generator import generate_series

STATION = "AWS-001"
DAYS = 40


def _suite(directory: Path, spikes: list[int]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    observations = generate_series(STATION, days=DAYS, seed=5)
    start = observations["time"][0]
    observations.with_columns(
        pl.when(pl.int_range(0, pl.len()).is_in(spikes))
        .then(pl.col("temperature") + 15.0)
        .otherwise(pl.col("temperature"))
        .alias("temperature")
    ).write_parquet(directory / f"{STATION}.parquet")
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
def tree(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    raw.mkdir()
    generate_series(STATION, days=DAYS, seed=5).write_parquet(raw / f"{STATION}.parquet")
    # Faults spread across the record so every cross-fitting fold contains some.
    _suite(tmp_path / "scenarios" / "val", spikes=list(range(120, 900, 40)))
    _suite(tmp_path / "scenarios" / "test", spikes=list(range(140, 920, 40)))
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


def _run(tree: Path) -> dict[str, Any]:
    assert bench_calibration.main(_arguments(tree)) == 0
    written = sorted((tree / "results").glob("*-calibration.json"))
    assert len(written) == 1
    payload: dict[str, Any] = json.loads(written[0].read_text(encoding="utf-8"))
    return payload


def test_the_fixed_variant_is_the_zero_optimism_control(tree: Path) -> None:
    """Nothing is fitted, so out-of-fold and in-sample scores are the same rows.

    A nonzero value here means the cross-fitting itself is introducing a difference,
    which would make the learned variant's figure uninterpretable.
    """
    payload = _run(tree)
    optimism = payload["results"]["fixed"]["optimism"]
    assert optimism["brier_in_sample_minus_crossfit"] == pytest.approx(0.0, abs=1e-12)
    assert optimism["ece_in_sample_minus_crossfit"] == pytest.approx(0.0, abs=1e-12)


def test_every_variant_reports_all_three_rows_and_the_optimism(tree: Path) -> None:
    payload = _run(tree)
    for variant in ("fixed", "learned"):
        rows = payload["results"][variant]
        assert set(rows) == {"uncalibrated", "crossfit", "in_sample", "optimism"}
        for row in ("uncalibrated", "crossfit", "in_sample"):
            assert rows[row]["calibration"]["rows"] > 0


def test_calibration_improves_the_uncalibrated_score(tree: Path) -> None:
    """The whole point: the raw fused score is not a probability, and saying so is
    only honest if the calibrated one is measurably better."""
    payload = _run(tree)
    for variant in ("fixed", "learned"):
        rows = payload["results"][variant]
        before = rows["uncalibrated"]["calibration"]["expected_calibration_error"]
        after = rows["crossfit"]["calibration"]["expected_calibration_error"]
        assert after <= before


def test_the_shipping_row_is_the_cross_fitted_one(tree: Path) -> None:
    """`in_sample` exists only to price the optimism; it must never be the headline."""
    payload = _run(tree)
    assert "why_crossfit" in payload["protocol"]
    assert "misuse" in json.dumps(payload["protocol"])


def test_the_four_display_bands_are_reported_with_what_they_contained(tree: Path) -> None:
    payload = _run(tree)
    for variant in ("fixed", "learned"):
        bands = payload["results"][variant]["crossfit"]["bands"]
        assert list(bands) == ["Normal", "Watch", "Suspicious", "Critical"]
        for entry in bands.values():
            assert "count" in entry
            assert "observed_frequency" in entry


def test_out_of_fold_scoring_covers_every_row(tree: Path) -> None:
    """A fold that silently dropped rows would calibrate on a subset without saying so."""
    payload = _run(tree)
    scored = payload["results"]["learned"]["crossfit"]["calibration"]["rows"]
    assert scored == payload["results"]["learned"]["uncalibrated"]["calibration"]["rows"]


def test_the_provenance_names_the_calibration_kind(tree: Path) -> None:
    payload = _run(tree)
    assert payload["kind"] == "calibration"
    assert payload["roadmap_section"] == "11.1"


def test_a_missing_suite_is_reported_rather_than_traced(tree: Path) -> None:
    assert bench_calibration.main(_arguments(tree, "absent")) == 1
