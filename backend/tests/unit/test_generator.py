"""Unit tests for the synthetic physics generator (ROADMAP §6.4) — the pure,
no-I/O half. File-writing and byte-reproducibility live in
`backend/tests/property/test_determinism.py`; the cross-timestep physical
invariants (`Td <= T`, `0 < RH <= 100`, `|dP/dt| < 10 hPa/h`) live in
`backend/tests/property/test_generator_invariants.py`.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import pytest

from app.engine.simulator.generator import (
    DEFAULT_START,
    build_arg_parser,
    derive_rng,
    generate_series,
)


class TestDeriveRng:
    """The generator must not seed every station off Python's built-in `hash`,
    which is salted per-process unless `PYTHONHASHSEED` is fixed — that would
    make "deterministic under a seed" true on one machine and false on the
    next. `derive_rng` uses a fixed-algorithm hash instead.
    """

    def test_the_same_seed_and_station_reproduce_the_same_generator(self) -> None:
        first = derive_rng(42, "AWS-001")
        second = derive_rng(42, "AWS-001")
        assert first.random(10).tolist() == second.random(10).tolist()

    def test_the_same_seed_with_different_stations_diverges(self) -> None:
        """A batch run generating several fallback stations under one shared
        `--seed` must not hand every station the identical noise sequence.
        """
        a = derive_rng(42, "AWS-001")
        b = derive_rng(42, "AWS-002")
        assert a.random(10).tolist() != b.random(10).tolist()

    def test_different_seeds_with_the_same_station_diverge(self) -> None:
        a = derive_rng(1, "AWS-001")
        b = derive_rng(2, "AWS-001")
        assert a.random(10).tolist() != b.random(10).tolist()

    def test_returns_a_numpy_generator(self) -> None:
        assert isinstance(derive_rng(0, "AWS-001"), np.random.Generator)


class TestGenerateSeriesShape:
    def test_row_count_is_hours_in_the_requested_days(self) -> None:
        df = generate_series("AWS-001", days=3, seed=1)
        assert df.height == 3 * 24

    def test_columns_are_exactly_the_three_measured_variables_plus_identity(
        self,
    ) -> None:
        """§2's locked scope: T, P, RH measured, nothing else. A fourth
        measured column here would be exactly the scope creep §21 flags.
        """
        df = generate_series("AWS-001", days=1, seed=1)
        assert set(df.columns) == {"station_id", "time", "temperature", "pressure", "humidity"}

    def test_station_id_is_constant_across_every_row(self) -> None:
        df = generate_series("AWS-007", days=2, seed=1)
        assert df["station_id"].unique().to_list() == ["AWS-007"]

    def test_rejects_zero_days(self) -> None:
        with pytest.raises(ValueError, match="days"):
            generate_series("AWS-001", days=0, seed=1)

    def test_rejects_negative_days(self) -> None:
        with pytest.raises(ValueError, match="days"):
            generate_series("AWS-001", days=-1, seed=1)


class TestGenerateSeriesTimestamps:
    """§6.5: UTC, timezone-aware, hourly."""

    def test_starts_at_the_requested_instant(self) -> None:
        start = dt.datetime(2025, 6, 1, tzinfo=dt.UTC)
        df = generate_series("AWS-001", days=1, seed=1, start=start)
        assert df["time"][0] == start

    def test_defaults_to_the_fixed_epoch_when_start_is_omitted(self) -> None:
        """CLI determinism needs a start time that does not depend on when the
        command happens to run — `DEFAULT_START` is a fixed constant, not
        `datetime.now()`.
        """
        df = generate_series("AWS-001", days=1, seed=1)
        assert df["time"][0] == DEFAULT_START

    def test_spacing_is_exactly_one_hour(self) -> None:
        df = generate_series("AWS-001", days=2, seed=1)
        deltas = df["time"].diff().drop_nulls().unique().to_list()
        assert deltas == [dt.timedelta(hours=1)]

    def test_the_last_row_is_the_final_hour_of_the_requested_span(self) -> None:
        start = dt.datetime(2025, 1, 1, tzinfo=dt.UTC)
        df = generate_series("AWS-001", days=1, seed=1, start=start)
        assert df["time"][-1] == start + dt.timedelta(hours=23)

    def test_rejects_a_naive_start(self) -> None:
        naive = dt.datetime(2025, 1, 1)  # noqa: DTZ001
        with pytest.raises(ValueError, match="naive"):
            generate_series("AWS-001", days=1, seed=1, start=naive)


class TestGenerateSeriesDeterminism:
    """CLAUDE.md's property-test list names this explicitly: "generator ...
    output byte-identical for a fixed seed." At the DataFrame level, that is
    value equality; the literal on-disk byte claim is exercised by the CLI in
    `property/test_determinism.py`.
    """

    def test_identical_arguments_produce_identical_values(self) -> None:
        first = generate_series("AWS-042", days=5, seed=42)
        second = generate_series("AWS-042", days=5, seed=42)
        assert first.equals(second)

    def test_a_different_seed_changes_the_series(self) -> None:
        first = generate_series("AWS-042", days=5, seed=1)
        second = generate_series("AWS-042", days=5, seed=2)
        assert not first.equals(second)


class TestGenerateSeriesPlausibility:
    """Coarse sanity, not the physical-invariant proof — that is
    `property/test_generator_invariants.py`'s job across many seeds and
    durations. These just catch a grossly broken parameterisation (e.g. a
    forgotten unit conversion putting temperature in Kelvin).
    """

    def test_temperature_stays_within_a_broad_plausible_band(self) -> None:
        df = generate_series("AWS-001", days=30, seed=7)
        assert df["temperature"].min() > -10.0  # type: ignore[operator]
        assert df["temperature"].max() < 55.0  # type: ignore[operator]

    def test_pressure_stays_near_a_sea_level_baseline(self) -> None:
        df = generate_series("AWS-001", days=30, seed=7)
        assert df["pressure"].min() > 950.0  # type: ignore[operator]
        assert df["pressure"].max() < 1075.0  # type: ignore[operator]

    def test_humidity_is_a_percentage(self) -> None:
        df = generate_series("AWS-001", days=30, seed=7)
        assert df["humidity"].min() > 0.0  # type: ignore[operator]
        assert df["humidity"].max() <= 100.0  # type: ignore[operator]


class TestArgParser:
    """Pure argparse construction and parsing — no I/O, no file writing."""

    def test_parses_the_roadmaps_literal_example_invocation(self) -> None:
        """`generator.py --station AWS-042 --days 365 --seed 42`, verbatim
        from §6.4, plus the `--out` this module adds for the CLI to be useful.
        """
        parser = build_arg_parser()
        args = parser.parse_args(
            ["--station", "AWS-042", "--days", "365", "--seed", "42", "--out", "x.parquet"]
        )
        assert args.station == "AWS-042"
        assert args.days == 365
        assert args.seed == 42
        assert args.out == "x.parquet"
        assert args.start is None

    def test_rejects_a_malformed_station_id(self) -> None:
        """Reuses `units.is_valid_station_id` rather than re-validating; this
        just confirms the CLI actually calls it.
        """
        parser = build_arg_parser()
        with pytest.raises(SystemExit):
            parser.parse_args(
                ["--station", "not-a-station", "--days", "1", "--seed", "1", "--out", "x.parquet"]
            )

    def test_accepts_an_explicit_start(self) -> None:
        parser = build_arg_parser()
        args = parser.parse_args(
            [
                "--station",
                "AWS-001",
                "--days",
                "1",
                "--seed",
                "1",
                "--out",
                "x.parquet",
                "--start",
                "2025-06-01T00:00:00Z",
            ]
        )
        assert args.start == "2025-06-01T00:00:00Z"
