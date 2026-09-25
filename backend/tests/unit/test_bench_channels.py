"""Tests for the §10.5 channel benchmark runner and its shared harness.

Two things here are genuinely new and neither is covered anywhere else, so both
get tests rather than trust.

**Grid regularisation.** `build_features` refuses a gapped hourly grid, and it is
right to -- every lag and rolling window is defined by position, so a silently
missing hour would make `lag_1h` mean two hours for every row after it and
nothing would fail. One of the nine vendored stations really is short a few dozen
hours, and the FaultLab suites inherit the gap. The baseline ladder never noticed
because its rungs call `add_rolling` directly; the first code to go through
`build_features` failed on it immediately.

**The fit/select/score protocol.** The ladder had two roles for its suites --
choose the operating point on `val`, apply it to `test`. Channels add a third
step, the fit, and the fit must not see the data being scored. These tests pin
where each of the three inputs comes from, because that is the part a reader will
most want to check and the part a refactor could most easily break.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import polars as pl
import pytest

from app.eval.harness import on_regular_hourly_grid

UTC = dt.UTC
START = dt.datetime(2021, 1, 1, tzinfo=UTC)


def _observations(
    hours: int, *, station: str = "AWS-001", spike_at: int | None = None
) -> pl.DataFrame:
    """A plausible station record: a daily cycle, optionally with one spike."""
    temperature = [20.0 + 5.0 * math.sin(2.0 * math.pi * i / 24.0) for i in range(hours)]
    if spike_at is not None:
        temperature[spike_at] = 200.0
    return pl.DataFrame(
        {
            "station_id": [station] * hours,
            "time": [START + dt.timedelta(hours=i) for i in range(hours)],
            "temperature": temperature,
            "pressure": [1010.0 + 2.0 * math.cos(2.0 * math.pi * i / 24.0) for i in range(hours)],
            "humidity": [60.0 - 10.0 * math.sin(2.0 * math.pi * i / 24.0) for i in range(hours)],
        }
    )


# ---------------------------------------------------------------------------
# grid regularisation
# ---------------------------------------------------------------------------


class TestRegularHourlyGrid:
    def test_a_missing_hour_becomes_a_row_that_reported_nothing(self) -> None:
        """The truthful encoding: the station existed that hour and said nothing.

        Not "the record skips from 02:00 to 04:00", which is what a gap means to
        every position-based feature downstream.
        """
        gapped = _observations(6).filter(pl.col("time") != START + dt.timedelta(hours=3))
        assert gapped.height == 5

        completed = on_regular_hourly_grid(gapped)

        assert completed.height == 6
        filled = completed.filter(pl.col("time") == START + dt.timedelta(hours=3))
        assert filled["temperature"].to_list() == [None]
        assert filled["pressure"].to_list() == [None]
        assert filled["humidity"].to_list() == [None]

    def test_the_filled_row_still_knows_which_station_it_belongs_to(self) -> None:
        """A null `station_id` would break every per-station group downstream."""
        gapped = _observations(6, station="AWS-007").filter(
            pl.col("time") != START + dt.timedelta(hours=2)
        )
        completed = on_regular_hourly_grid(gapped)
        assert completed["station_id"].unique().to_list() == ["AWS-007"]

    def test_a_complete_grid_is_returned_untouched(self) -> None:
        """Applying this everywhere has to be free, or it will not be applied
        everywhere."""
        complete = _observations(48)
        assert on_regular_hourly_grid(complete).equals(complete)

    def test_column_order_survives_the_reindex(self) -> None:
        """The join puts `time` first; the frame's own order has to come back,
        because the feature library and the parquet schema both depend on it."""
        gapped = _observations(6).filter(pl.col("time") != START + dt.timedelta(hours=1))
        assert on_regular_hourly_grid(gapped).columns == gapped.columns

    def test_rows_are_only_ever_added_never_dropped(self) -> None:
        """Every observed timestamp must survive: this fills gaps, it does not
        resample, deduplicate or trim."""
        gapped = _observations(10).filter(pl.col("time") != START + dt.timedelta(hours=4))
        completed = on_regular_hourly_grid(gapped)
        observed = set(gapped["time"].to_list())
        assert observed <= set(completed["time"].to_list())
        assert completed.filter(pl.col("temperature").is_not_null()).height == gapped.height

    def test_an_empty_frame_is_left_alone(self) -> None:
        """There is no grid to build between no timestamps, and `min()` of an
        empty series is null -- which would produce a nonsense range."""
        empty = _observations(4).clear()
        assert on_regular_hourly_grid(empty).height == 0


# ---------------------------------------------------------------------------
# the fit/select/score protocol
# ---------------------------------------------------------------------------


def _write_suite(directory: Path, *, hours: int, spike_at: int, station: str = "AWS-001") -> None:
    """One station's scenario suite: observations, labels, holdout and seal."""
    directory.mkdir(parents=True, exist_ok=True)
    _observations(hours, station=station, spike_at=spike_at).write_parquet(
        directory / f"{station}.parquet"
    )
    spike_time = START + dt.timedelta(hours=spike_at)
    pl.DataFrame(
        {
            "station_id": [station],
            "variable": ["temperature"],
            "fault_type": ["SPIKE"],
            "severity_band": ["gross"],
            "t_start": [spike_time],
            "t_end": [spike_time],
            "injected_magnitude": [180.0],
            "scenario_id": ["synthetic-0001"],
            "seed": [1],
        },
        schema_overrides={
            "t_start": pl.Datetime(time_unit="us", time_zone="UTC"),
            "t_end": pl.Datetime(time_unit="us", time_zone="UTC"),
        },
    ).write_parquet(directory / f"{station}.labels.parquet")
    (directory / "HOLDOUT.json").write_text(
        json.dumps(
            [
                {
                    "station_id": station,
                    "start": (START + dt.timedelta(hours=10)).isoformat(),
                    "end": (START + dt.timedelta(hours=20)).isoformat(),
                    "reason": "synthetic holdout window",
                }
            ]
        ),
        encoding="utf-8",
    )
    (directory / "SEAL.json").write_text(json.dumps({"digest": "0" * 64}), encoding="utf-8")


@pytest.fixture
def benchmark_tree(tmp_path: Path) -> Path:
    """A raw record plus `val` and `test` suites that spike at different hours."""
    hours = 400
    raw = tmp_path / "raw"
    raw.mkdir()
    _observations(hours).write_parquet(raw / "AWS-001.parquet")
    _write_suite(tmp_path / "scenarios" / "val", hours=hours, spike_at=300)
    _write_suite(tmp_path / "scenarios" / "test", hours=hours, spike_at=350)
    (tmp_path / "MANIFEST.json").write_text(json.dumps({"synthetic": True}), encoding="utf-8")
    return tmp_path


class TestTheFitSource:
    def test_channels_are_fitted_on_the_raw_record_not_on_the_suite(
        self, benchmark_tree: Path
    ) -> None:
        """The whole reason the runner takes a `--raw` argument.

        The suite contains a 200 degC spike; the raw record does not. Had the fit
        read the suite, the fitted quartiles would have stretched to cover that
        spike and the fence would sit far above it. Asserting the spike lands
        *outside* the fitted fence is what distinguishes the two sources -- a fit
        that had seen the spike could not produce this.
        """
        import bench_channels

        fitted = bench_channels.fit_channels(benchmark_tree / "raw", ["AWS-001"])
        channel = fitted["statistical"]["AWS-001"]
        reference = channel.reference["temperature"]  # type: ignore[attr-defined]

        assert reference.fence_upper < 200.0
        assert reference.fence_width > 0.0

    def test_every_seeded_channel_is_fitted_under_the_seed_the_results_file_records(
        self, tmp_path: Path
    ) -> None:
        """§14.6: a recorded seed that the measured components never received is
        provenance that describes nothing. The results file and `config_hash` carry
        `BENCHMARK_SEED`, and the ladder's Isolation Forest rung runs under it, so
        Channel B must too or the two are compared under different randomness.

        Asserted on the fitted estimators themselves, not on the channel objects, so
        a seed accepted and then not passed on also fails. A noisy generator record
        rather than the periodic one above: an exactly periodic record makes the
        coherence deltas rank-deficient, the robust covariance is not fitted, and
        this assertion would pass vacuously.
        """
        import bench_channels

        from app.engine.simulator.generator import generate_series
        from app.eval.harness import BENCHMARK_SEED

        raw = tmp_path / "raw"
        raw.mkdir()
        generate_series("AWS-001", days=30, seed=7).write_parquet(raw / "AWS-001.parquet")

        fitted = bench_channels.fit_channels(raw, ["AWS-001"])
        forest = fitted["isolation"]["AWS-001"].reference.forest  # type: ignore[attr-defined]
        covariance = fitted["coherence"]["AWS-001"].reference.covariance  # type: ignore[attr-defined]
        regressors = fitted["temporal"]["AWS-001"].reference.variables  # type: ignore[attr-defined]

        assert covariance is not None
        assert forest.random_state == BENCHMARK_SEED
        assert covariance.random_state == BENCHMARK_SEED
        for model in regressors.values():
            assert model.full_model.random_state == BENCHMARK_SEED
            assert all(fold.random_state == BENCHMARK_SEED for fold in model.fold_models)


class TestTheRunner:
    def test_it_writes_a_results_file_with_the_provenance_block(self, benchmark_tree: Path) -> None:
        """§14.6: no number reaches a document except from a file carrying this.

        `fit_source` is asserted alongside the rest because "fitted on clean
        data" is ambiguous until the file says *which* clean data -- and a reader
        judging these numbers needs that more than they need the seed.
        """
        import bench_channels

        out = benchmark_tree / "results"
        exit_code = bench_channels.main(
            [
                "--scenarios",
                str(benchmark_tree / "scenarios"),
                "--raw",
                str(benchmark_tree / "raw"),
                "--out",
                str(out),
                "--data-manifest",
                str(benchmark_tree / "MANIFEST.json"),
            ]
        )
        assert exit_code == 0

        written = sorted(out.glob("*-channels.json"))
        assert len(written) == 1
        payload = json.loads(written[0].read_text(encoding="utf-8"))

        for key in (
            "kind",
            "git_sha",
            "seed",
            "config_hash",
            "dataset_manifest_sha256",
            "scenario_suite_digest",
            "fit_source",
            "selection_suite",
            "scoring_suite",
            "stations",
            "hardware",
            "python",
        ):
            assert key in payload, f"provenance is missing {key}"

        assert payload["kind"] == "evidence-channels"
        assert payload["selection_suite"] == "val"
        assert payload["scoring_suite"] == "test"
        assert payload["stations"] == ["AWS-001"]

        # §17.2's P4 gate is "each channel benchmarked individually" -- all five.
        # A channel written, tested and quietly never registered here would leave
        # the gate green over four.
        assert set(payload["results"]) == {
            "statistical",
            "isolation",
            "temporal",
            "coherence",
            "persistence",
            "reanalysis",  # Channel F, ADR-0088
        }

        statistical = payload["results"]["statistical"]
        assert set(statistical) >= {
            "label",
            "threshold",
            "pointwise",
            "average_precision",
            "false_alarm_rate_per_station_day",
            "event",
            "extreme_preservation",
        }

    def test_a_missing_suite_is_reported_rather_than_traced(self, benchmark_tree: Path) -> None:
        """A runner that has nothing to run should say so and exit non-zero."""
        import bench_channels

        assert (
            bench_channels.main(
                [
                    "--scenarios",
                    str(benchmark_tree / "nowhere"),
                    "--raw",
                    str(benchmark_tree / "raw"),
                    "--out",
                    str(benchmark_tree / "results"),
                    "--data-manifest",
                    str(benchmark_tree / "MANIFEST.json"),
                ]
            )
            == 1
        )

    def test_a_missing_raw_record_is_reported_rather_than_traced(
        self, benchmark_tree: Path
    ) -> None:
        """Channels cannot be fitted without clean data, and the message should
        name `make data` rather than surfacing a parquet error nine frames down."""
        import bench_channels

        assert (
            bench_channels.main(
                [
                    "--scenarios",
                    str(benchmark_tree / "scenarios"),
                    "--raw",
                    str(benchmark_tree / "nowhere"),
                    "--out",
                    str(benchmark_tree / "results"),
                    "--data-manifest",
                    str(benchmark_tree / "MANIFEST.json"),
                ]
            )
            == 1
        )
