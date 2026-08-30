"""Unit tests for Layer-0 QC (ROADMAP §10.1) — hard checks before any feature
is computed.

Covers testing-matrix rows **TM-08** (missing block → `MISSING`), **TM-11**
(`Td > T` → Layer-0 hard flag, exact, no ML invoked), and **TM-18** (boundary
values, tested at the bound on both sides, not near it).

Layer 0 is deliberately narrow. §10.1's table defines rules that produce only
three of the five `QCFlag` codes — `GOOD` (0), `ERRONEOUS` (3), `MISSING` (9).
`INCONSISTENT` (1) and `DOUBTFUL` (2) belong to checks this layer does not run;
a test asserting Layer 0 never emits them is the guard against a later change
smuggling a heuristic threshold into what §10.1 requires to be exact.

Two rows the §10.1 table lists under "Layer 0" are *not* enforced here:
heartbeat gap detection maps to the `COMMUNICATION` root cause, which is P6
territory (§12.1); non-monotonic-time rejection is an ingestion-pipeline
concern, filed as **TM-16**/**TM-17** at P7 in `docs/TESTING_MATRIX.md`. This
module exposes the pure predicates both later layers need
(`has_heartbeat_gap`, `is_time_monotonic`) without performing the
classification or the rejection itself.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.engine.qc_layer0 import (
    evaluate_observation,
    evaluate_psychrometric,
    evaluate_range,
    has_heartbeat_gap,
    is_time_monotonic,
    mask_erroneous,
)
from app.schemas.common import QCFlag, Variable


class TestEvaluateRangeMissingness:
    """§10.1's Missing row: value is NULL → flag 9, checked before range."""

    def test_a_missing_value_is_flagged_missing_regardless_of_variable(self) -> None:
        assert evaluate_range(None, Variable.TEMPERATURE) == QCFlag.MISSING
        assert evaluate_range(None, Variable.PRESSURE) == QCFlag.MISSING
        assert evaluate_range(None, Variable.HUMIDITY) == QCFlag.MISSING


class TestEvaluateRangeTemperature:
    """ROADMAP section 10.1: -40 <= T <= 60 degC, both ends inclusive."""

    @pytest.mark.parametrize("value", [-40.0, 0.0, 25.4, 60.0])
    def test_accepts_values_inside_the_range(self, value: float) -> None:
        assert evaluate_range(value, Variable.TEMPERATURE) == QCFlag.GOOD

    def test_accepts_the_exact_lower_bound(self) -> None:
        """TM-18: test at the bound, not near it."""
        assert evaluate_range(-40.0, Variable.TEMPERATURE) == QCFlag.GOOD

    def test_accepts_the_exact_upper_bound(self) -> None:
        assert evaluate_range(60.0, Variable.TEMPERATURE) == QCFlag.GOOD

    def test_rejects_one_hundredth_below_the_lower_bound(self) -> None:
        """The off-by-one TM-18 exists to catch: not `< -40` but `<= -40.01`."""
        assert evaluate_range(-40.01, Variable.TEMPERATURE) == QCFlag.ERRONEOUS

    def test_rejects_one_hundredth_above_the_upper_bound(self) -> None:
        assert evaluate_range(60.01, Variable.TEMPERATURE) == QCFlag.ERRONEOUS

    def test_rejects_a_grossly_out_of_range_sentinel(self) -> None:
        """The canonical bad-data sentinel §10.1's own prose warns about."""
        assert evaluate_range(-999.0, Variable.TEMPERATURE) == QCFlag.ERRONEOUS


class TestEvaluateRangePressure:
    """§10.1: 850 ≤ P ≤ 1080 hPa, both ends inclusive."""

    def test_accepts_the_exact_lower_bound(self) -> None:
        assert evaluate_range(850.0, Variable.PRESSURE) == QCFlag.GOOD

    def test_accepts_the_exact_upper_bound(self) -> None:
        assert evaluate_range(1080.0, Variable.PRESSURE) == QCFlag.GOOD

    def test_rejects_one_hundredth_below_the_lower_bound(self) -> None:
        assert evaluate_range(849.99, Variable.PRESSURE) == QCFlag.ERRONEOUS

    def test_rejects_one_hundredth_above_the_upper_bound(self) -> None:
        assert evaluate_range(1080.01, Variable.PRESSURE) == QCFlag.ERRONEOUS

    def test_accepts_a_typical_sea_level_reading(self) -> None:
        assert evaluate_range(1013.25, Variable.PRESSURE) == QCFlag.GOOD


class TestEvaluateRangeHumidity:
    """§10.1: `0 < RH <= 100` — the lower bound is exclusive, the upper
    inclusive. The asymmetry is the point: RH of exactly zero does not occur at
    the surface and §10.1 classes it as suspect, not valid.
    """

    def test_accepts_the_exact_upper_bound(self) -> None:
        assert evaluate_range(100.0, Variable.HUMIDITY) == QCFlag.GOOD

    def test_rejects_the_exact_lower_bound(self) -> None:
        """Zero itself is rejected — the lower bound is exclusive, not inclusive
        like the other two variables' bounds. A test that used -0.01 here would
        miss this asymmetry entirely.
        """
        assert evaluate_range(0.0, Variable.HUMIDITY) == QCFlag.ERRONEOUS

    def test_accepts_a_value_just_above_zero(self) -> None:
        assert evaluate_range(0.01, Variable.HUMIDITY) == QCFlag.GOOD

    def test_rejects_one_hundredth_above_the_upper_bound(self) -> None:
        assert evaluate_range(100.01, Variable.HUMIDITY) == QCFlag.ERRONEOUS

    def test_rejects_a_negative_value(self) -> None:
        assert evaluate_range(-5.0, Variable.HUMIDITY) == QCFlag.ERRONEOUS


class TestEvaluatePsychrometric:
    """TM-11: `Td > T` caught at Layer 0, exact, before any feature exists.

    `ObservedValues` (§15.1) never carries a raw dew point — only T, P, RH — so
    there is no *ingested* Td for this check to disagree with directly (§6.5:
    dew point is derived, never ingested as truth). The check that matters here
    is therefore whether deriving Td from the raw (T, RH) pair, done exactly per
    §10.2, could ever violate `Td <= T`. `physics.dew_point` guarantees it
    cannot for any RH inside its supported domain — so this function's real job
    is refusing to let a corrupted RH escape as a crash or as a silent bad
    derivation, converting it into the same `ERRONEOUS` verdict a raw
    out-of-range RH already gets from `evaluate_range`.
    """

    def test_a_consistent_pair_is_good(self) -> None:
        assert evaluate_psychrometric(20.0, 50.0) == QCFlag.GOOD

    def test_saturation_is_good(self) -> None:
        assert evaluate_psychrometric(15.0, 100.0) == QCFlag.GOOD

    def test_humidity_below_the_physics_modules_floor_is_erroneous(self) -> None:
        """`RH = 5e-324` satisfies `evaluate_range`'s `0 < RH` test but sits
        below `physics.MIN_RELATIVE_HUMIDITY_PERCENT` (ADR-0011) — the case
        that made `physics.dew_point` raise a bare `math domain error` before
        that floor existed. Layer 0 must convert the domain failure into an
        exact QC verdict, not let it propagate as an unhandled exception into
        whatever calls this during ingestion.
        """
        assert evaluate_psychrometric(20.0, 5e-324) == QCFlag.ERRONEOUS

    def test_is_exact_not_a_score(self) -> None:
        """The `score 1.0, no ML invoked` half of TM-11's expectation, translated
        to what exists at P1: the verdict is one of exactly two `QCFlag`
        members, produced by a pure function with no model, no threshold tuned
        from data, and no randomness — `evaluate_psychrometric` is not a class,
        holds no state, and calls nothing but `physics.dew_point`.
        """
        result = evaluate_psychrometric(20.0, 50.0)
        assert result in (QCFlag.GOOD, QCFlag.ERRONEOUS)


class TestEvaluateObservation:
    """The per-observation entry point: three variables in, a `QCVerdict` out.
    Combines range/missingness with the psychrometric cross-check.
    """

    def test_a_fully_valid_observation_is_all_good(self) -> None:
        flags = evaluate_observation(temperature=25.0, pressure=1013.0, humidity=60.0)
        assert flags.temperature == QCFlag.GOOD
        assert flags.pressure == QCFlag.GOOD
        assert flags.humidity == QCFlag.GOOD

    def test_missing_temperature_flags_only_temperature(self) -> None:
        """TM-08: a missing block flags MISSING — and only the absent
        variable, not the two that are present and valid.
        """
        flags = evaluate_observation(temperature=None, pressure=1013.0, humidity=60.0)
        assert flags.temperature == QCFlag.MISSING
        assert flags.pressure == QCFlag.GOOD
        assert flags.humidity == QCFlag.GOOD

    def test_all_three_missing_flags_all_three(self) -> None:
        flags = evaluate_observation(temperature=None, pressure=None, humidity=None)
        assert flags.temperature == QCFlag.MISSING
        assert flags.pressure == QCFlag.MISSING
        assert flags.humidity == QCFlag.MISSING

    def test_an_out_of_range_pressure_does_not_affect_the_other_two(self) -> None:
        flags = evaluate_observation(temperature=25.0, pressure=700.0, humidity=60.0)
        assert flags.temperature == QCFlag.GOOD
        assert flags.pressure == QCFlag.ERRONEOUS
        assert flags.humidity == QCFlag.GOOD

    def test_a_corrupted_humidity_flags_humidity_via_the_psychrometric_check(self) -> None:
        """TM-11 at the whole-observation level: the caller does not need to
        know the failure came from the cross-variable check rather than the
        plain range check — either way `humidity` comes back `ERRONEOUS` and
        `temperature` is untouched.
        """
        flags = evaluate_observation(temperature=20.0, pressure=1013.0, humidity=5e-324)
        assert flags.humidity == QCFlag.ERRONEOUS
        assert flags.temperature == QCFlag.GOOD

    def test_an_erroneous_temperature_skips_the_psychrometric_check_rather_than_misattributing(
        self,
    ) -> None:
        """The design decision `test_masking_is_independent_per_variable` relies
        on, pinned directly: with temperature already `ERRONEOUS` (a -999
        sentinel), the psychrometric check does not run against it.

        If it did, `physics.dew_point(-999.0, humidity)` would raise —
        -999 sits below the Magnus pole (`physics.MAGNUS_C = 243.04`) — for a
        reason that is entirely about the temperature, and
        `evaluate_psychrometric` would report it as `humidity` being
        `ERRONEOUS`. That is a real observation with a real broken sensor
        (temperature) reported as the wrong sensor being broken. Root-cause
        *attribution* is P6 (§12.2); Layer 0 stays out of that game by not
        guessing when its own inputs are already unreliable.
        """
        flags = evaluate_observation(temperature=-999.0, pressure=1013.0, humidity=60.0)
        assert flags.temperature == QCFlag.ERRONEOUS
        assert flags.humidity == QCFlag.GOOD

    def test_a_missing_temperature_skips_the_psychrometric_check_rather_than_crashing(
        self,
    ) -> None:
        """The psychrometric check needs both T and RH. When either is absent
        there is nothing to cross-check, and the missing variable's own
        `MISSING` flag already says everything that needs saying — it must not
        be additionally, and wrongly, reported as `ERRONEOUS`.
        """
        flags = evaluate_observation(temperature=None, pressure=1013.0, humidity=60.0)
        assert flags.temperature == QCFlag.MISSING
        assert flags.humidity == QCFlag.GOOD

    def test_only_the_three_layer_zero_codes_are_ever_produced(self) -> None:
        """§10.1 defines rules producing GOOD, ERRONEOUS, and MISSING only.
        `INCONSISTENT` and `DOUBTFUL` belong to checks this layer does not run;
        emitting either here would be a heuristic pretending to be exact.
        """
        cases = [
            (25.0, 1013.0, 60.0),
            (None, 1013.0, 60.0),
            (-999.0, 1013.0, 60.0),
            (20.0, 1013.0, 5e-324),
            (None, None, None),
        ]
        allowed = {QCFlag.GOOD, QCFlag.ERRONEOUS, QCFlag.MISSING}
        for t, p, rh in cases:
            flags = evaluate_observation(temperature=t, pressure=p, humidity=rh)
            assert flags.temperature in allowed
            assert flags.pressure in allowed
            assert flags.humidity in allowed


class TestMaskErroneous:
    """§10.1's mandate, verbatim: "Erroneous values must not enter rolling
    statistics ... Mask first, compute second." This is the primitive that
    makes that structural rather than a convention someone has to remember at
    §10.3.
    """

    def test_a_good_value_passes_through_unchanged(self) -> None:
        flags = evaluate_observation(temperature=25.0, pressure=1013.0, humidity=60.0)
        masked = mask_erroneous(temperature=25.0, pressure=1013.0, humidity=60.0, flags=flags)
        assert masked == {"temperature": 25.0, "pressure": 1013.0, "humidity": 60.0}

    def test_an_erroneous_value_is_masked_to_none(self) -> None:
        """The exact failure mode §10.1 names: a -999 sentinel must not survive
        to poison a rolling mean.
        """
        flags = evaluate_observation(temperature=-999.0, pressure=1013.0, humidity=60.0)
        masked = mask_erroneous(temperature=-999.0, pressure=1013.0, humidity=60.0, flags=flags)
        assert masked["temperature"] is None
        assert masked["pressure"] == 1013.0
        assert masked["humidity"] == 60.0

    def test_a_missing_value_stays_none(self) -> None:
        flags = evaluate_observation(temperature=None, pressure=1013.0, humidity=60.0)
        masked = mask_erroneous(temperature=None, pressure=1013.0, humidity=60.0, flags=flags)
        assert masked["temperature"] is None

    def test_masking_is_independent_per_variable(self) -> None:
        """Two variables independently bad on their own range checks —
        deliberately not the psychrometric case, which needs temperature to be
        `GOOD` before it runs at all (see `evaluate_observation`): deriving a
        dew point against a temperature already known to be a sentinel like
        -999 would raise for a *temperature* reason and get misattributed to
        humidity.
        """
        flags = evaluate_observation(temperature=-999.0, pressure=1013.0, humidity=150.0)
        masked = mask_erroneous(temperature=-999.0, pressure=1013.0, humidity=150.0, flags=flags)
        assert masked["temperature"] is None
        assert masked["pressure"] == 1013.0
        assert masked["humidity"] is None


class TestHeartbeatGap:
    """§10.1: no observation within 2x the expected interval.

    Only the predicate lives here. Mapping a detected gap to the
    `COMMUNICATION` root cause is P6 (§12.1) — `docs/TESTING_MATRIX.md` files
    that classification as TM-09, not here.
    """

    def test_no_gap_within_the_expected_interval(self) -> None:
        previous = dt.datetime(2026, 8, 30, 12, 0, 0, tzinfo=dt.UTC)
        current = dt.datetime(2026, 8, 30, 13, 0, 0, tzinfo=dt.UTC)
        assert not has_heartbeat_gap(previous, current, expected_interval=dt.timedelta(hours=1))

    def test_no_gap_at_exactly_twice_the_expected_interval(self) -> None:
        """`no observation within 2x` reads as a strict inequality: exactly
        2x is the last still-acceptable gap, not the first violating one.
        """
        previous = dt.datetime(2026, 8, 30, 12, 0, 0, tzinfo=dt.UTC)
        current = dt.datetime(2026, 8, 30, 14, 0, 0, tzinfo=dt.UTC)
        assert not has_heartbeat_gap(previous, current, expected_interval=dt.timedelta(hours=1))

    def test_a_gap_just_over_twice_the_expected_interval_is_detected(self) -> None:
        previous = dt.datetime(2026, 8, 30, 12, 0, 0, tzinfo=dt.UTC)
        current = dt.datetime(2026, 8, 30, 14, 0, 1, tzinfo=dt.UTC)
        assert has_heartbeat_gap(previous, current, expected_interval=dt.timedelta(hours=1))

    def test_a_large_gap_is_detected(self) -> None:
        previous = dt.datetime(2026, 8, 30, 12, 0, 0, tzinfo=dt.UTC)
        current = dt.datetime(2026, 8, 31, 12, 0, 0, tzinfo=dt.UTC)
        assert has_heartbeat_gap(previous, current, expected_interval=dt.timedelta(hours=1))

    def test_rejects_a_naive_previous_timestamp(self) -> None:
        """§6.5: never a naive datetime. A silent zone guess here would corrupt
        the very gap this function exists to measure.
        """
        naive = dt.datetime(2026, 8, 30, 12, 0, 0)  # noqa: DTZ001
        aware = dt.datetime(2026, 8, 30, 13, 0, 0, tzinfo=dt.UTC)
        with pytest.raises(ValueError, match="naive"):
            has_heartbeat_gap(naive, aware, expected_interval=dt.timedelta(hours=1))


class TestTimeMonotonic:
    """§10.1: `t > t_prev`; no duplicates. Enforcing rejection at ingestion is
    P7 (TM-16, TM-17); this is the predicate that enforcement will call.
    """

    def test_a_later_timestamp_is_monotonic(self) -> None:
        previous = dt.datetime(2026, 8, 30, 12, 0, 0, tzinfo=dt.UTC)
        current = dt.datetime(2026, 8, 30, 12, 30, 0, tzinfo=dt.UTC)
        assert is_time_monotonic(previous, current)

    def test_a_duplicate_timestamp_is_not_monotonic(self) -> None:
        """`t > t_prev` is strict — TM-16's duplicate-timestamp case."""
        same = dt.datetime(2026, 8, 30, 12, 0, 0, tzinfo=dt.UTC)
        assert not is_time_monotonic(same, same)

    def test_an_earlier_timestamp_is_not_monotonic(self) -> None:
        """TM-17's out-of-order case."""
        previous = dt.datetime(2026, 8, 30, 12, 0, 0, tzinfo=dt.UTC)
        current = dt.datetime(2026, 8, 30, 11, 0, 0, tzinfo=dt.UTC)
        assert not is_time_monotonic(previous, current)

    def test_rejects_a_naive_timestamp(self) -> None:
        naive = dt.datetime(2026, 8, 30, 12, 0, 0)  # noqa: DTZ001
        aware = dt.datetime(2026, 8, 30, 13, 0, 0, tzinfo=dt.UTC)
        with pytest.raises(ValueError, match="naive"):
            is_time_monotonic(naive, aware)
