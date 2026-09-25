"""Tests for the §14.3 ablation runner (`make bench-ablation`).

The runner's protocol is what these pin, not its numbers: each fusion variant is
built over each configuration, its operating point comes from `val`, it is scored
on `test`, and every ablated configuration is compared with the full system by the
pre-registered significance tests (ADR-0030). A tiny generated benchmark tree keeps
it fast; the real run is `make bench-ablation`.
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


def test_it_writes_every_variant_and_configuration_with_the_significance_block(
    benchmark_tree: Path,
) -> None:
    import bench_ablation

    assert bench_ablation.main(_arguments(benchmark_tree)) == 0

    written = sorted((benchmark_tree / "results").glob("*-ablation.json"))
    assert len(written) == 1
    payload = json.loads(written[0].read_text(encoding="utf-8"))

    assert payload["kind"] == "ablation"
    assert payload["selection_suite"] == "val"
    assert payload["scoring_suite"] == "test"
    for key in ("git_sha", "seed", "config_hash", "scenario_suite_digest", "hardware"):
        assert key in payload

    blueprint = {
        "full",
        "minus_statistical",
        "minus_isolation",
        "minus_temporal",
        "minus_coherence",
        "minus_persistence",
    }
    # ADR-0088 §3: the fixed variant is the five-channel blueprint; Channel F is learned-only.
    assert set(payload["results"]["fixed"]) == blueprint
    assert set(payload["results"]["learned"]) == blueprint | {"minus_reanalysis"}
    assert "reanalysis" not in payload["results"]["fixed"]["full"]["channels"]
    assert "reanalysis" in payload["results"]["learned"]["full"]["channels"]

    for variant in ("fixed", "learned"):
        rows = payload["results"][variant]
        assert "isolation" in rows["full"]["channels"]
        assert "isolation" not in rows["minus_isolation"]["channels"]
        for row in rows.values():
            assert {"threshold", "pointwise", "event", "extreme_preservation"} <= set(row)

        for name in set(rows) - {"full"}:
            tests = payload["significance"][variant][name]
            for metric in ("event_detection", "precision", "extreme_preservation"):
                assert 0.0 < tests[metric]["p_value"] <= 1.0
                assert isinstance(tests[metric]["significant"], bool)
            assert isinstance(tests["significant_drop"], bool)

    learned = payload["results"]["learned"]
    assert set(learned["minus_isolation"]["coefficients"]) == {
        "statistical",
        "temporal",
        "coherence",
        "persistence",
        "reanalysis",
    }
    assert set(learned["full"]["coefficients"]) == {
        "statistical",
        "isolation",
        "temporal",
        "coherence",
        "persistence",
        "reanalysis",
    }

    assert set(payload["verdicts"]) == {
        "statistical",
        "isolation",
        "temporal",
        "coherence",
        "persistence",
        "reanalysis",
    }
    # Channel F is fused by the learned variant alone, so it is judged there alone.
    assert set(payload["verdicts"]["reanalysis"]["significant_drop_by_variant"]) == {"learned"}
    assert set(payload["verdicts"]["isolation"]["significant_drop_by_variant"]) == {
        "fixed",
        "learned",
    }
    for verdict in payload["verdicts"].values():
        assert isinstance(verdict["redundant"], bool)
        assert verdict["rule"]


def test_a_missing_suite_is_reported_rather_than_traced(benchmark_tree: Path) -> None:
    import bench_ablation

    assert bench_ablation.main(_arguments(benchmark_tree, scenarios="nowhere")) == 1
