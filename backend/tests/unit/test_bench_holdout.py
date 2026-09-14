"""Tests for §14.1's station-holdout split (`make bench-holdout`, ADR-0038).

The protocol, not the numbers. The load-bearing one is
`test_the_fold_layer_is_derived_without_the_held_out_station`: if a fold's fusion,
threshold or `lambda` had seen the station it is about to score, the whole table
would measure nothing while looking entirely plausible — every row would still be
populated and the deltas would still be small, which is exactly what a passing
result looks like.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import bench_holdout
import polars as pl
import pytest

from app.engine.simulator.generator import generate_series

STATIONS = ("AWS-001", "AWS-002", "AWS-003")
DAYS = 40


def _suite(directory: Path, spikes: list[int]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    start = None
    for offset, station in enumerate(STATIONS):
        observations = generate_series(station, days=DAYS, seed=5 + offset)
        start = observations["time"][0]
        shifted = [hour + offset for hour in spikes]
        observations.with_columns(
            pl.when(pl.int_range(0, pl.len()).is_in(shifted))
            .then(pl.col("temperature") + 15.0)
            .otherwise(pl.col("temperature"))
            .alias("temperature")
        ).write_parquet(directory / f"{station}.parquet")
        times = [start + dt.timedelta(hours=hour) for hour in shifted]
        pl.DataFrame(
            {
                "station_id": [station] * len(shifted),
                "variable": ["temperature"] * len(shifted),
                "fault_type": ["SPIKE"] * len(shifted),
                "severity_band": ["gross"] * len(shifted),
                "t_start": times,
                "t_end": times,
                "injected_magnitude": [15.0] * len(shifted),
                "scenario_id": [f"synthetic-{index}" for index in range(len(shifted))],
                "seed": [1] * len(shifted),
            },
            schema_overrides={
                "t_start": pl.Datetime(time_unit="us", time_zone="UTC"),
                "t_end": pl.Datetime(time_unit="us", time_zone="UTC"),
            },
        ).write_parquet(directory / f"{station}.labels.parquet")

    assert start is not None
    (directory / "HOLDOUT.json").write_text(
        json.dumps(
            [
                {
                    "station_id": STATIONS[0],
                    "start": (start + dt.timedelta(hours=300)).isoformat(),
                    "end": (start + dt.timedelta(hours=310)).isoformat(),
                    "reason": "synthetic holdout window",
                }
            ]
        ),
        encoding="utf-8",
    )
    (directory / "SEAL.json").write_text(json.dumps({"digest": "0" * 64}), encoding="utf-8")


@pytest.fixture(scope="module")
def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("holdout")
    raw = root / "raw"
    raw.mkdir()
    for offset, station in enumerate(STATIONS):
        generate_series(station, days=DAYS, seed=5 + offset).write_parquet(
            raw / f"{station}.parquet"
        )
    _suite(root / "scenarios" / "val", spikes=list(range(120, 900, 40)))
    _suite(root / "scenarios" / "test", spikes=list(range(140, 920, 40)))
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
    assert bench_holdout.main(_arguments(tree)) == 0
    written = sorted((tree / "results").glob("*-holdout.json"))
    assert len(written) == 1
    loaded: dict[str, Any] = json.loads(written[0].read_text(encoding="utf-8"))
    return loaded


def test_every_station_is_held_out_exactly_once(payload: dict[str, Any]) -> None:
    """§14.1's question is asked of each station, so none may be quietly skipped."""
    for variant in ("fixed", "learned"):
        by_station = payload["results"][variant]["by_station"]
        assert sorted(by_station) == sorted(STATIONS)


def test_the_fold_layer_is_derived_without_the_held_out_station(
    tree: Path, payload: dict[str, Any]
) -> None:
    """Re-derive one fold's operating point from the complement and compare.

    A fold that had seen its own station would still produce a full, plausible
    table -- which is why this is checked against an independently computed value
    rather than against the table's own internal consistency.
    """
    import bench_channels
    import bench_guard

    from app.eval.harness import load_holdout, stations_in

    scenarios = tree / "scenarios"
    selection = scenarios / bench_channels.SELECTION_SUITE
    stations = stations_in(selection)
    fitted = bench_channels.fit_channels(tree / "raw", stations)
    guards = bench_guard.fit_guards(tree / "raw", stations)
    val = bench_guard.score_suite(selection, stations, fitted, guards)

    held_out = 1
    keep = [index for index in range(len(stations)) if index != held_out]
    _, threshold, lam = bench_holdout._fit_supervised(
        "learned", val, keep, stations, load_holdout(selection)
    )

    reported = payload["results"]["learned"]["by_station"][stations[held_out]]
    assert reported["fold_threshold"] == pytest.approx(threshold)
    assert reported["fold_lambda"] == pytest.approx(lam)


def test_the_delta_is_unseen_minus_shipping(payload: dict[str, Any]) -> None:
    for variant in ("fixed", "learned"):
        for row in payload["results"][variant]["by_station"].values():
            unseen = row["unseen"]["pointwise"]["f1"]
            shipping = row["shipping"]["pointwise"]["f1"]
            assert row["delta"]["f1"] == pytest.approx(unseen - shipping)


def test_both_rows_score_the_same_station_on_the_same_suite(payload: dict[str, Any]) -> None:
    """The comparison is a station against itself; different row sets would make
    the delta meaningless."""
    for variant in ("fixed", "learned"):
        for row in payload["results"][variant]["by_station"].values():
            unseen, shipping = row["unseen"]["pointwise"], row["shipping"]["pointwise"]
            assert (
                unseen["true_positives"] + unseen["false_negatives"]
                == shipping["true_positives"] + shipping["false_negatives"]
            )


def test_the_protocol_records_what_was_not_held_out(payload: dict[str, Any]) -> None:
    """The per-station channel fits stay in, and the file has to say so -- a reader
    must not conclude the system works on a station with no data at all."""
    protocol = payload["protocol"]
    assert "not_held_out" in protocol
    assert "no labels" in protocol["not_held_out"]
    assert protocol["no_retuning_on_the_held_out_station"] is True


def test_the_provenance_names_the_holdout_kind(payload: dict[str, Any]) -> None:
    assert payload["kind"] == "holdout"
    assert payload["roadmap_section"] == "14.1"


def test_a_missing_suite_is_reported_rather_than_traced(tree: Path) -> None:
    assert bench_holdout.main(_arguments(tree, "absent")) == 1
