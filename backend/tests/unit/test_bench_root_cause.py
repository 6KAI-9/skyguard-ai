"""Tests for §12.1's stage-1 versus stage-2 benchmark (`make bench-root-cause`, ADR-0045).

The protocol, not the numbers. The load-bearing one is
`test_the_verdict_follows_the_registered_rule_and_nothing_else`: the result file must say
which classifier ships, and that answer must be decision 5's bootstrap bound read
mechanically -- not a larger macro-F1, which is what a reader will reach for first.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import bench_root_cause
import polars as pl
import pytest

from app.engine.simulator.generator import generate_series

STATION = "AWS-001"
DAYS = 40
SIGMA_R = {"temperature": 0.6, "pressure": 0.3, "humidity": 3.0}


def _suite(directory: Path, shift: int) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    clean = generate_series(STATION, days=DAYS, seed=5)
    start = clean["time"][0]
    # Every window sits apart from every other, except one deliberate overlap below.
    spikes = [hour + shift for hour in range(100, 300, 25)]
    frozen = (300 + shift, 311 + shift)
    offset = (500 + shift, 559 + shift)
    outage = (700 + shift, 705 + shift)
    # A spike label inside the outage's window: one row carrying two fault types.
    overlap = 702 + shift

    index = pl.int_range(0, pl.len())
    temperature = (
        pl.when(index.is_between(*outage))
        .then(None)
        .when(index.is_in(spikes))
        .then(pl.col("temperature") + 15.0)
        .when(index.is_between(*frozen))
        .then(pl.col("temperature").gather(frozen[0]).first())
        .otherwise(pl.col("temperature"))
    )
    humidity = (
        pl.when(index.is_between(*outage))
        .then(None)
        .when(index.is_between(*offset))
        .then(pl.col("humidity") + 9.0)
        .otherwise(pl.col("humidity"))
    )
    pressure = pl.when(index.is_between(*outage)).then(None).otherwise(pl.col("pressure"))
    clean.with_columns(
        temperature.alias("temperature"), humidity.alias("humidity"), pressure.alias("pressure")
    ).write_parquet(directory / f"{STATION}.parquet")

    windows: list[tuple[str | None, str, int, int]] = [
        ("temperature", "SPIKE", hour, hour) for hour in spikes
    ]
    windows += [
        ("temperature", "FROZEN", *frozen),
        ("humidity", "CALIBRATION_OFFSET", *offset),
        (None, "COMMUNICATION", *outage),
        ("temperature", "SPIKE", overlap, overlap),
    ]
    pl.DataFrame(
        {
            "station_id": [STATION] * len(windows),
            "variable": [window[0] for window in windows],
            "fault_type": [window[1] for window in windows],
            "severity_band": ["gross"] * len(windows),
            "t_start": [start + dt.timedelta(hours=window[2]) for window in windows],
            "t_end": [start + dt.timedelta(hours=window[3]) for window in windows],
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
    manifest = {"suite": directory.name, "stations": [{"station_id": STATION, "sigma_r": SIGMA_R}]}
    (directory / "MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    (directory / "SEAL.json").write_text(json.dumps({"digest": "0" * 64}), encoding="utf-8")


@pytest.fixture(scope="module")
def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("root_cause")
    raw = root / "raw"
    raw.mkdir()
    generate_series(STATION, days=DAYS, seed=5).write_parquet(raw / f"{STATION}.parquet")
    for suite, shift in (("dev", 0), ("val", 3), ("test", 6)):
        _suite(root / "scenarios" / suite, shift)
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
    assert bench_root_cause.main(_arguments(tree)) == 0
    written = sorted((tree / "results").glob("*-root_cause.json"))
    assert len(written) == 1
    loaded: dict[str, Any] = json.loads(written[0].read_text(encoding="utf-8"))
    return loaded


def test_the_verdict_follows_the_registered_rule_and_nothing_else(payload: dict[str, Any]) -> None:
    test = payload["results"]["suites"]["test"]
    lower = test["comparison"]["lower"]

    assert payload["results"]["ships"] == ("stage2" if lower > 0.0 else "tree")
    assert payload["results"]["decided_on"] == "test"


def test_both_classifiers_are_scored_on_val_and_test_and_neither_on_dev(
    payload: dict[str, Any],
) -> None:
    suites = payload["results"]["suites"]

    assert set(suites) == {"val", "test"}
    for suite in suites.values():
        for name in ("tree", "stage2"):
            assert set(suite[name]) >= {"macro_f1", "per_class", "confusion", "unknown_rate"}
        assert set(suite["comparison"]) == {"difference", "lower", "resamples", "windows"}


def test_stage2_learns_from_dev_alone(payload: dict[str, Any]) -> None:
    training = payload["results"]["training"]

    assert training["suite"] == "dev"
    assert sum(training["rows_per_class"].values()) == training["rows"]
    assert "station_id" not in training["columns"]
    assert "time" not in training["columns"]


def test_a_row_carrying_two_fault_types_is_set_aside_and_counted(payload: dict[str, Any]) -> None:
    test = payload["results"]["suites"]["test"]

    assert test["ambiguous_rows"] == 1
    # 8 spikes, 12 frozen hours, 60 offset hours, and 5 of the outage's 6 hours once the
    # overlapping one is set aside.
    assert test["rows"] == 8 + 12 + 60 + 5
    assert test["tree"]["rows"] == test["rows"] == test["stage2"]["rows"]


def test_the_tree_may_abstain_and_stage2_may_not(payload: dict[str, Any]) -> None:
    test = payload["results"]["suites"]["test"]

    assert test["tree"]["unknown_rate"] is not None
    assert test["stage2"]["unknown_rate"] == 0.0
    assert all(row["UNKNOWN"] == 0 for row in test["stage2"]["confusion"].values())


def test_clean_rows_are_context_for_the_tree_only(payload: dict[str, Any]) -> None:
    clean = payload["results"]["suites"]["test"]["tree_on_clean_rows"]

    assert clean["rows"] > 0
    assert 0.0 <= clean["named_a_fault_rate"] <= 1.0
    assert sum(clean["outputs"].values()) == clean["rows"]


def test_the_provenance_names_the_root_cause_kind(payload: dict[str, Any]) -> None:
    assert payload["kind"] == "root_cause"
    assert payload["roadmap_section"] == "12.1"
    assert payload["protocol"]["adr"] == "ADR-0045"


def test_a_missing_suite_is_reported_rather_than_traced(tree: Path) -> None:
    assert bench_root_cause.main(_arguments(tree, scenarios="nowhere")) == 1
