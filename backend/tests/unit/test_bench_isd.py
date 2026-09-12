"""Tests for §14.4's real-label evaluation (`make bench-isd`, ADR-0033).

What these pin is the **protocol**, not the numbers. The protocol was fixed before
the first number existed, and the two rules most easily broken later are the ones
that would quietly inflate the headline:

* **Only rows NOAA actually examined are compared.** ISD is 3-hourly and the record
  is hourly, so most rows carry no verdict. Counting those as clean negatives would
  put rows NOAA never looked at into the denominator of an agreement rate --
  comparing SkyGuard against silence.
* **The operating point is held from `val` and nothing is re-optimised on ISD.**
  Re-choosing a threshold against the yardstick would measure the fit rather than
  the agreement (ADR-0032's lesson, ADR-0033 decision 4). The test for this runs the
  whole evaluation twice against *different* NOAA flags and requires the operating
  point and `lambda` not to move.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import bench_isd
import polars as pl
import pytest

from app.engine.simulator.generator import generate_series

STATION = "AWS-001"
DAYS = 30


def _suite(directory: Path, spikes: list[int]) -> None:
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
    (directory / "MANIFEST.json").write_text(json.dumps({"suite": "val"}), encoding="utf-8")


def _isd(directory: Path, suspect_hours: list[int], *, every: int = 3) -> None:
    """A 3-hourly NOAA record over the same station, with a few suspect codes."""
    directory.mkdir(parents=True, exist_ok=True)
    observations = generate_series(STATION, days=DAYS, seed=5)
    sampled = observations.with_row_index("index").filter(pl.col("index") % every == 0)
    codes = ["2" if int(index) in suspect_hours else "1" for index in sampled["index"].to_list()]
    pl.DataFrame(
        {
            "time": sampled["time"],
            "temperature": sampled["temperature"],
            "pressure": sampled["pressure"],
            "dew_point": sampled["temperature"] - 5.0,
            "temperature_quality": codes,
            "dew_point_quality": ["1"] * sampled.height,
            "pressure_quality": ["1"] * sampled.height,
        }
    ).write_parquet(directory / f"{STATION}.parquet")


@pytest.fixture
def isd_tree(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    raw.mkdir()
    generate_series(STATION, days=DAYS, seed=5).write_parquet(raw / f"{STATION}.parquet")
    _suite(tmp_path / "scenarios" / "val", spikes=[400, 470, 540, 610, 680])
    _isd(tmp_path / "isd", suspect_hours=[402, 471, 543, 612, 681])
    (tmp_path / "MANIFEST.json").write_text(json.dumps({"synthetic": True}), encoding="utf-8")
    (tmp_path / "ISD_MANIFEST.json").write_text(json.dumps({"isd": True}), encoding="utf-8")
    return tmp_path


def _arguments(tree: Path, isd: str = "isd") -> list[str]:
    return [
        "--scenarios",
        str(tree / "scenarios"),
        "--raw",
        str(tree / "raw"),
        "--isd",
        str(tree / isd),
        "--out",
        str(tree / "results"),
        "--data-manifest",
        str(tree / "MANIFEST.json"),
        "--isd-manifest",
        str(tree / "ISD_MANIFEST.json"),
    ]


def _run(tree: Path, isd: str = "isd") -> dict[str, Any]:
    assert bench_isd.main(_arguments(tree, isd)) == 0
    written = sorted((tree / "results").glob("*-isd.json"))
    assert len(written) == 1
    loaded: dict[str, Any] = json.loads(written[0].read_text(encoding="utf-8"))
    return loaded


def test_it_reports_both_variants_ungated_and_guarded(isd_tree: Path) -> None:
    payload = _run(isd_tree)
    for variant in ("fixed", "learned"):
        for gating in ("ungated", "guarded"):
            pooled = payload["results"][variant][gating]["pooled"]
            assert pooled["rows"] > 0
            assert set(payload["results"][variant][gating]) == {
                "pooled",
                "by_variable",
                "by_station",
            }


def test_rows_noaa_never_examined_are_excluded(isd_tree: Path) -> None:
    """The comparison runs only on rows carrying a quality code (decision 10).

    The ISD record here is 3-hourly over an hourly raw record, so exactly one row
    in three is judged. If unexamined rows leaked into the table, `rows` would be
    the full hourly count instead.
    """
    payload = _run(isd_tree)
    scored = payload["label_set"]["rows_scored"]
    judged = payload["label_set"]["rows_judged"]

    assert judged < scored
    assert judged == pytest.approx(scored / 3, rel=0.02)
    for variant in ("fixed", "learned"):
        assert payload["results"][variant]["ungated"]["pooled"]["rows"] == judged


def test_the_operating_point_is_held_from_val_not_rechosen_on_isd(isd_tree: Path) -> None:
    """Nothing about the ISD labels may move the threshold (decision 4).

    Re-running with a *different* set of NOAA flags must leave the operating point
    and lambda exactly where `val` put them. If the runner ever tuned against the
    yardstick, these would move.
    """
    first = _run(isd_tree)

    _isd(isd_tree / "isd-other", suspect_hours=[12, 33, 54, 75, 96])
    for stale in (isd_tree / "results").glob("*-isd.json"):
        stale.unlink()
    second = _run(isd_tree, isd="isd-other")

    for variant in ("fixed", "learned"):
        assert first["results"][variant]["threshold"] == second["results"][variant]["threshold"]
        assert first["results"][variant]["lambda"] == second["results"][variant]["lambda"]


def test_a_station_with_no_noaa_flag_is_excluded_and_named(isd_tree: Path) -> None:
    """Silently dropping a station from a validation set is how a table becomes
    wrong three weeks later, in a deck (decision 3)."""
    _isd(isd_tree / "isd-clean", suspect_hours=[])
    assert bench_isd.main(_arguments(isd_tree, "isd-clean")) == 1


def test_the_join_is_measured_per_station_not_assumed(isd_tree: Path) -> None:
    payload = _run(isd_tree)
    agreement = payload["source_agreement"]
    assert set(agreement) == {"pooled", "by_station"}
    station = agreement["by_station"][STATION]["temperature"]
    assert station["compared"] > 0
    assert station["identical"] == station["compared"]


def test_the_audit_sample_holds_only_genuine_disagreements(isd_tree: Path) -> None:
    """§14.4's hand-audit costs human time; an agreeing row in the sample wastes it."""
    payload = _run(isd_tree)
    for variant in ("fixed", "learned"):
        for row in payload["audit_sample"][variant]["missed"]:
            assert row["positive"] is True
            assert row["flagged"] is False
        for row in payload["audit_sample"][variant]["extra"]:
            assert row["positive"] is False
            assert row["flagged"] is True


def test_the_positive_count_matches_the_disjunction_of_the_variables(isd_tree: Path) -> None:
    """A row flagged on two variables is one bad row, not two (decision 2)."""
    payload = _run(isd_tree)
    by_variable = payload["label_set"]["positives_by_variable"]
    assert payload["label_set"]["rows_positive"] <= sum(by_variable.values())
    assert payload["label_set"]["rows_positive"] > 0


def test_the_provenance_names_the_real_record_and_the_label_manifest(isd_tree: Path) -> None:
    """This run never reads the sealed `test` suite, so it must not claim its seal."""
    payload = _run(isd_tree)
    assert payload["kind"] == "isd"
    assert payload["roadmap_section"] == "14.4"
    assert "data/isd" in payload["scoring_suite"]
    assert len(payload["label_set"]["isd_manifest_sha256"]) == 64
    assert len(payload["scenario_suite_digest"]) == 64


def test_a_missing_label_set_is_reported_rather_than_traced(isd_tree: Path) -> None:
    assert bench_isd.main(_arguments(isd_tree, "isd-absent")) == 1
