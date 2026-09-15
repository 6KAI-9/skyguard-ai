"""Tests for §13.4's correction benchmark (`make bench-correction`, ADR-0043).

The protocol, not the numbers. The load-bearing one is
`test_skyguard_is_asked_the_same_hole_as_the_imputers`: if the ensemble were handed the
faulted reading while KNN and MICE got a blank, it would answer every hour of a long
offset window from the corrupted values around it, the table would still be fully
populated, and it would compare two different questions while looking like one.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import bench_correction
import numpy as np
import polars as pl
import pytest

from app.engine.correction import ESTIMATORS, MEASURED_VARIABLES
from app.engine.simulator.generator import generate_series

STATION = "AWS-001"
DAYS = 40
PRIMARY = {"carry_forward", "interpolation", "rolling_median", "knn", "mice", "skyguard"}


def _suite(directory: Path, shift: int) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    clean = generate_series(STATION, days=DAYS, seed=5)
    start = clean["time"][0]
    spikes = [hour + shift for hour in range(100, 800, 60)]
    offset = (400 + shift, 459 + shift)
    outage = (600 + shift, 604 + shift)

    index = pl.int_range(0, pl.len())
    in_outage = index.is_between(*outage)
    clean.with_columns(
        pl.when(in_outage)
        .then(None)
        .when(index.is_in(spikes))
        .then(pl.col("temperature") + 15.0)
        .otherwise(pl.col("temperature"))
        .alias("temperature"),
        pl.when(in_outage).then(None).otherwise(pl.col("pressure")).alias("pressure"),
        pl.when(in_outage)
        .then(None)
        .when(index.is_between(*offset))
        .then(pl.col("humidity") + 8.0)
        .otherwise(pl.col("humidity"))
        .alias("humidity"),
    ).write_parquet(directory / f"{STATION}.parquet")

    windows: list[tuple[str | None, str, str, int, int]] = [
        ("temperature", "SPIKE", "gross", hour, hour) for hour in spikes
    ]
    windows.append(("humidity", "CALIBRATION_OFFSET", "moderate", *offset))
    windows.append((None, "COMMUNICATION", "severe", *outage))
    pl.DataFrame(
        {
            "station_id": [STATION] * len(windows),
            "variable": [window[0] for window in windows],
            "fault_type": [window[1] for window in windows],
            "severity_band": [window[2] for window in windows],
            "t_start": [start + dt.timedelta(hours=window[3]) for window in windows],
            "t_end": [start + dt.timedelta(hours=window[4]) for window in windows],
            "injected_magnitude": [1.0] * len(windows),
            "scenario_id": [f"synthetic-{number}" for number in range(len(windows))],
            "seed": [1] * len(windows),
        },
        schema_overrides={
            "variable": pl.String,
            "t_start": pl.Datetime(time_unit="us", time_zone="UTC"),
            "t_end": pl.Datetime(time_unit="us", time_zone="UTC"),
        },
    ).write_parquet(directory / f"{STATION}.labels.parquet")
    (directory / "SEAL.json").write_text(json.dumps({"digest": "0" * 64}), encoding="utf-8")


@pytest.fixture(scope="module")
def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("correction")
    raw = root / "raw"
    raw.mkdir()
    generate_series(STATION, days=DAYS, seed=5).write_parquet(raw / f"{STATION}.parquet")
    _suite(root / "scenarios" / "val", shift=0)
    _suite(root / "scenarios" / "test", shift=7)
    (root / "MANIFEST.json").write_text(json.dumps({"synthetic": True}), encoding="utf-8")
    return root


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


@pytest.fixture(scope="module")
def payload(tree: Path) -> dict[str, Any]:
    assert bench_correction.main(_arguments(tree)) == 0
    written = sorted((tree / "results").glob("*-correction.json"))
    assert len(written) == 1
    loaded: dict[str, Any] = json.loads(written[0].read_text(encoding="utf-8"))
    return loaded


def _cell(payload: dict[str, Any], variable: str, fault: str, band: str) -> dict[str, Any]:
    cell: dict[str, Any] = payload["results"]["table"][variable][fault][band]
    return cell


def test_skyguard_is_asked_the_same_hole_as_the_imputers(payload: dict[str, Any]) -> None:
    """Sixty masked hours: KNN answers them all, the ensemble cannot past the first."""
    cell = _cell(payload, "humidity", "CALIBRATION_OFFSET", "moderate")

    assert cell["rows"] == 60
    assert cell["methods"]["knn"]["answer_rate"] == 1.0
    assert cell["methods"]["skyguard"]["answered"] <= 2
    assert cell["common_rows"] == cell["methods"]["skyguard"]["answered"]


def test_cells_are_split_by_variable_as_well_as_fault_and_band(payload: dict[str, Any]) -> None:
    """An MAE pooled over degrees, hectopascals and percent is not a number."""
    table = payload["results"]["table"]

    assert set(table) == set(MEASURED_VARIABLES)
    assert "SPIKE" in table["temperature"]
    assert "SPIKE" not in table["humidity"]


def test_a_communication_outage_is_scored_for_all_three_variables(
    payload: dict[str, Any],
) -> None:
    for variable in MEASURED_VARIABLES:
        assert _cell(payload, variable, "COMMUNICATION", "severe")["rows"] == 5


def test_every_primary_method_is_scored_in_every_cell(payload: dict[str, Any]) -> None:
    for faults in payload["results"]["table"].values():
        for bands in faults.values():
            for cell in bands.values():
                assert set(cell["methods"]) == PRIMARY


def test_the_forecast_only_row_is_reported_outside_the_ranking(payload: dict[str, Any]) -> None:
    cell = _cell(payload, "temperature", "SPIKE", "gross")

    assert "skyguard_forecast_only" not in cell["methods"]
    assert set(cell["forecast_only"]) >= {"answered", "answer_rate", "mae", "rmse"}
    assert set(cell["coverage"]) == {"two_sided", "forecast_only"}


def test_the_best_method_is_named_only_over_common_rows(payload: dict[str, Any]) -> None:
    cell = _cell(payload, "temperature", "SPIKE", "gross")
    common = {name: score["common_mae"] for name, score in cell["methods"].items()}

    assert cell["common_rows"] > 0
    assert cell["best_on_common_rows"] == min(common, key=lambda name: common[name])


def test_the_summary_is_a_mean_over_ranked_cells_never_a_pooled_mae(
    payload: dict[str, Any],
) -> None:
    ranked = [
        cell
        for bands in payload["results"]["table"]["temperature"].values()
        for cell in bands.values()
        if cell["common_rows"] > 0
    ]
    summary = payload["results"]["summary"]["temperature"]

    assert summary["cells_ranked"] == len(ranked)
    expected = float(np.mean([cell["methods"]["knn"]["common_mae"] for cell in ranked]))
    assert summary["mean_common_mae"]["knn"] == pytest.approx(expected)


def test_the_derivation_is_per_variable_and_carries_every_estimator(
    payload: dict[str, Any],
) -> None:
    derivation = payload["results"]["derivation"]

    assert set(derivation) == set(MEASURED_VARIABLES)
    for entry in derivation.values():
        assert set(entry["weights"]) == set(ESTIMATORS)
        low, high = entry["residual_quantiles"]
        assert low <= high
        assert entry["interval_width"] == pytest.approx(high - low)
        assert entry["probes"] > 0
    assert payload["protocol"]["derived_on"] == "val"


def test_the_gate_reports_what_it_auto_corrected_against_the_best_baseline(
    payload: dict[str, Any],
) -> None:
    gate = _cell(payload, "temperature", "SPIKE", "gross")["gate"]

    assert set(gate) == {"auto_corrected", "auto_rate", "auto_mae", "best_baseline_mae"}
    assert 0.0 <= gate["auto_rate"] <= 1.0


def test_the_provenance_names_the_correction_kind(payload: dict[str, Any]) -> None:
    assert payload["kind"] == "correction"
    assert payload["roadmap_section"] == "13.4"


def test_a_missing_suite_is_reported_rather_than_traced(tree: Path) -> None:
    assert bench_correction.main(_arguments(tree, scenarios="nowhere")) == 1
