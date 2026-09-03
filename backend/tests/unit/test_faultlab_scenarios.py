"""Tests for `app.faultlab.scenarios` — §9.2's realism rules, which matter more
than the injectors.

§9.2 says so itself: "Injection realism rules — these matter more than the
injectors." Each rule below exists because breaking it produces a benchmark
that looks *better*, not one that looks broken:

- Inject at 20 per cent instead of 0.5-5 per cent and every metric improves,
  because the prior shifted, not the detector.
- Skip a severity band and the headline F1 rises, because the hard cases are
  simply absent.
- Inject into the extreme-event holdout and EEPR measures detection rather than
  preservation — it stops being the thing that makes this project distinctive.

None of those show up as a failure anywhere. They show up as good numbers. So
they are asserted here and re-asserted by the gate.
"""

from __future__ import annotations

import datetime as dt
import functools

import polars as pl
import pytest

from app.faultlab.residual_scale import seasonal_persistence_scale
from app.faultlab.scenarios import (
    BASE_RATE_RANGE,
    SUITES,
    HoldoutWindow,
    SuiteSpec,
    build_suite,
    load_scenarios,
    select_extreme_holdout,
)
from app.schemas.common import FaultType, SeverityBand

START = dt.datetime(2023, 1, 1, tzinfo=dt.UTC)


@functools.lru_cache(maxsize=4)
def _station_frame(station_id: str = "AWS-001", hours: int = 24 * 365 * 4) -> pl.DataFrame:
    """A long, gently varying series — long enough that a 0.5-5 per cent base
    rate is expressible at all, and varying enough that `sigma_r` is non-zero.

    **Every variable carries a seeded aperiodic component, and that is load
    bearing rather than decoration.** `sigma_r` now comes from seasonally
    adjusted persistence (ADR-0017), which annihilates a linear trend and *any*
    24-periodic shape exactly. An earlier version of this fixture built
    pressure from a pure 12-hour sinusoid and humidity from a pure 24-hour one,
    both of which are 24-periodic, so both estimated `sigma_r` at about 1e-13:
    every pressure and humidity fault built from it changed the data by
    nothing at all while still being labelled as faulted. Nothing failed,
    because these tests assert labels and base rates rather than magnitudes.

    Real instruments do not produce pure sinusoids. The noise is seeded, so the
    fixture stays deterministic (PROP-05).
    """
    import math
    import random

    rng = random.Random(20260903)
    return pl.DataFrame(
        {
            "station_id": [station_id] * hours,
            "time": [START + dt.timedelta(hours=h) for h in range(hours)],
            "temperature": [
                25.0
                + 6.0 * math.sin(2 * math.pi * h / 24.0)
                + 0.4 * math.sin(h * 1.7)
                + rng.gauss(0.0, 0.3)
                for h in range(hours)
            ],
            "pressure": [
                1010.0 + 2.0 * math.sin(2 * math.pi * h / 12.0) + rng.gauss(0.0, 0.3)
                for h in range(hours)
            ],
            "humidity": [
                60.0 + 8.0 * math.sin(2 * math.pi * h / 24.0 + 3.1) + rng.gauss(0.0, 1.5)
                for h in range(hours)
            ],
        }
    )


DEV = SuiteSpec(name="dev", seed_start=1000, seed_end=1099, sealed=False)


class TestSuiteSpec:
    def test_seed_ranges_match_section_9_3(self) -> None:
        """§9.3 fixes the three ranges. Overlapping them would let a threshold
        tuned on val be validated against the same injections on test.
        """
        from app.faultlab.scenarios import SUITES

        assert SUITES["dev"].seed_start == 1000
        assert SUITES["val"].seed_start == 2000
        assert SUITES["test"].seed_start == 3000
        assert all(spec.seed_end - spec.seed_start == 99 for spec in SUITES.values())

    def test_only_the_test_suite_is_sealed(self) -> None:
        """§9.3: test/ is opened exactly once, at P9. dev and val are working
        sets; marking them sealed would be theatre, and marking test/ unsealed
        would be a lie the demo could act on.
        """
        from app.faultlab.scenarios import SUITES

        assert SUITES["test"].sealed is True
        assert SUITES["dev"].sealed is False
        assert SUITES["val"].sealed is False

    def test_the_three_seed_ranges_do_not_overlap(self) -> None:
        from app.faultlab.scenarios import SUITES

        ranges = [range(s.seed_start, s.seed_end + 1) for s in SUITES.values()]
        for i, first in enumerate(ranges):
            for second in ranges[i + 1 :]:
                assert not set(first) & set(second)


class TestBaseRate:
    def test_the_declared_range_is_the_one_section_9_2_gives(self) -> None:
        """0.5-5 per cent. §9.2 is explicit that 20 per cent "makes every
        metric look better and invalidates the whole benchmark."
        """
        assert BASE_RATE_RANGE == (0.005, 0.05)

    def test_a_built_suite_lands_inside_the_declared_range(self) -> None:
        result = build_suite(
            _station_frame(),
            suite=DEV,
            scenarios=load_scenarios(),
            holdout=(),
            max_base_rate=0.02,
        )
        low, high = BASE_RATE_RANGE
        assert low <= result.base_rate <= high

    def test_a_ceiling_a_stratified_pass_cannot_fit_under_is_refused(self) -> None:
        """The tension §9.2 creates, surfaced rather than resolved silently.
        One stratified pass is 92 injections; squeezed under a 0.5 per cent
        ceiling on this series it cannot fit, and the only ways to make it fit
        are dropping a severity band or shortening a fault — both of which
        violate the rule that "matters more than the injectors".
        """
        with pytest.raises(ValueError, match="ceiling"):
            build_suite(
                _station_frame(),
                suite=DEV,
                scenarios=load_scenarios(),
                holdout=(),
                max_base_rate=0.005,
            )

    def test_reports_the_rate_it_actually_achieved(self) -> None:
        """Not the ceiling it was given. A suite that reported its ceiling
        would let a 4 per cent suite be described as whatever the caller asked
        for, and §14.3 stratifies real metrics by this number.
        """
        result = build_suite(
            _station_frame(),
            suite=DEV,
            scenarios=load_scenarios(),
            holdout=(),
            max_base_rate=0.05,
        )
        assert result.base_rate == pytest.approx(result.faulted_rows / result.total_rows)
        assert result.base_rate < 0.05

    def test_refuses_a_ceiling_outside_section_9_2s_range(self) -> None:
        """The failure mode §9.2 names, refused at the door rather than caught
        later by the gate.
        """
        with pytest.raises(ValueError, match="base rate"):
            build_suite(
                _station_frame(),
                suite=DEV,
                scenarios=load_scenarios(),
                holdout=(),
                max_base_rate=0.20,
            )


class TestSeverityStratification:
    def test_every_severity_band_appears(self) -> None:
        """§9.2: "Severity stratification is mandatory." A suite missing the
        mild band reports a flattering F1 because the hard cases are absent,
        not because the detector is good.
        """
        result = build_suite(
            _station_frame(),
            suite=DEV,
            scenarios=load_scenarios(),
            holdout=(),
            max_base_rate=0.03,
        )
        bands = {label.severity_band for label in result.labels}
        assert bands == set(SeverityBand)

    def test_every_fault_type_in_the_scenario_set_appears(self) -> None:
        result = build_suite(
            _station_frame(),
            suite=DEV,
            scenarios=load_scenarios(),
            holdout=(),
            max_base_rate=0.03,
        )
        injected = {label.fault_type for label in result.labels}
        assert injected == set(FaultType)


class TestExtremeHoldout:
    def test_nothing_is_injected_into_a_holdout_window(self) -> None:
        """§9.2: "Never inject into the extreme-event holdout. Real extremes
        stay clean so EEPR measures preservation, not detection." A single
        injection inside one turns the project's distinctive metric into an
        ordinary one.
        """
        holdout = (
            HoldoutWindow(
                station_id="AWS-001",
                start=START + dt.timedelta(days=10),
                end=START + dt.timedelta(days=60),
                reason="test fixture",
            ),
        )
        result = build_suite(
            _station_frame(),
            suite=DEV,
            scenarios=load_scenarios(),
            holdout=holdout,
            max_base_rate=0.03,
        )
        for label in result.labels:
            assert not (label.t_start < holdout[0].end and label.t_end >= holdout[0].start), label

    def test_a_holdout_covering_everything_is_refused_rather_than_silently_empty(
        self,
    ) -> None:
        """Returning an empty suite would read as "no faults to inject" and
        pass a base-rate check that divides by the count it never made.
        """
        holdout = (
            HoldoutWindow(
                station_id="AWS-001",
                start=START - dt.timedelta(days=1),
                end=START + dt.timedelta(days=99999),
                reason="test fixture",
            ),
        )
        with pytest.raises(ValueError, match="holdout"):
            build_suite(
                _station_frame(),
                suite=DEV,
                scenarios=load_scenarios(),
                holdout=holdout,
                max_base_rate=0.03,
            )


class TestDeterminism:
    def test_the_same_suite_and_seed_reproduce_byte_identical_output(self) -> None:
        """§9.2 and PROP-05, at the suite level rather than the injector level.
        This is the claim the demo depends on.
        """
        kwargs = {
            "suite": DEV,
            "scenarios": load_scenarios(),
            "holdout": (),
            "max_base_rate": 0.02,
        }
        first = build_suite(_station_frame(), **kwargs)  # type: ignore[arg-type]
        second = build_suite(_station_frame(), **kwargs)  # type: ignore[arg-type]
        assert first.frame.serialize() == second.frame.serialize()
        assert first.labels == second.labels

    def test_a_different_suite_produces_different_injections(self) -> None:
        """The other half. dev and val must not be the same faults under
        different names, or tuning on val is tuning on dev.
        """
        val = SuiteSpec(name="val", seed_start=2000, seed_end=2099, sealed=False)
        common = {"scenarios": load_scenarios(), "holdout": (), "max_base_rate": 0.02}
        dev_result = build_suite(_station_frame(), suite=DEV, **common)  # type: ignore[arg-type]
        val_result = build_suite(_station_frame(), suite=val, **common)  # type: ignore[arg-type]
        assert dev_result.frame.serialize() != val_result.frame.serialize()


class TestRawImmutability:
    def test_the_clean_frame_is_never_mutated(self) -> None:
        frame = _station_frame().clone()
        before = frame.clone()
        build_suite(
            frame,
            suite=DEV,
            scenarios=load_scenarios(),
            holdout=(),
            max_base_rate=0.02,
        )
        assert frame.equals(before)


class TestScenarioDefinitions:
    def test_the_shipped_scenarios_cover_all_nine_fault_types(self) -> None:
        covered = {scenario.fault_type for scenario in load_scenarios()}
        assert covered == set(FaultType)

    def test_every_scenario_declares_at_least_one_severity_band(self) -> None:
        for scenario in load_scenarios():
            assert scenario.severity_bands, scenario.id

    def test_communication_scenarios_name_no_variable(self) -> None:
        """COMMUNICATION is station-wide; a scenario listing variables for it
        would produce injections the contract's own validator refuses.
        """
        for scenario in load_scenarios():
            if scenario.fault_type is FaultType.COMMUNICATION:
                assert scenario.variables == []


class TestSelectExtremeHoldout:
    def test_selects_windows_around_the_hottest_days(self) -> None:
        """The holdout has to be derived from the data by a stated rule, not
        hand-picked — otherwise "we held out the extremes" is unfalsifiable.
        """
        frame = _station_frame()
        hot = frame.with_columns(
            pl.when(
                pl.col("time").is_between(
                    START + dt.timedelta(days=50), START + dt.timedelta(days=52)
                )
            )
            .then(pl.col("temperature") + 15.0)
            .otherwise(pl.col("temperature"))
            .alias("temperature")
        )
        windows = select_extreme_holdout(hot, station_id="AWS-001")
        assert windows
        assert any(w.start <= START + dt.timedelta(days=51) <= w.end for w in windows)

    def test_every_selected_window_says_why_it_was_selected(self) -> None:
        """A holdout window without a reason is a hole in the benchmark nobody
        can audit later.
        """
        frame = _station_frame()
        for window in select_extreme_holdout(frame, station_id="AWS-001"):
            assert window.reason


class TestSuiteReportsItsSigma:
    """The `sigma_r` a suite was built with is part of the suite's provenance.

    §14.6 requires every number in a document to originate in a generated file.
    `sigma_r` is not a metric, but it is the parameter every injected magnitude
    is `k * sigma_r` of, so a suite whose sigma is recorded only in an ADR's
    prose cannot be audited against the artefact it produced. ADR-0017 changed
    the estimator; this is what stops the next change being invisible.
    """

    def test_the_result_carries_the_sigma_r_each_variable_was_scaled_by(self) -> None:
        frame = _station_frame()

        result = build_suite(
            frame,
            suite=SUITES["dev"],
            scenarios=load_scenarios(),
            holdout=(),
        )

        assert set(result.sigma_r) == {"temperature", "pressure", "humidity"}
        assert all(value > 0.0 for value in result.sigma_r.values())

    def test_the_reported_sigma_is_the_one_the_estimator_gives(self) -> None:
        """Reported, not recomputed differently. If these could drift apart the
        manifest would describe a suite that was never built.
        """
        frame = _station_frame()

        result = build_suite(
            frame,
            suite=SUITES["dev"],
            scenarios=load_scenarios(),
            holdout=(),
        )

        assert result.sigma_r["temperature"] == pytest.approx(
            seasonal_persistence_scale(frame["temperature"].to_list(), allow_degenerate=False)
        )

    def test_the_faults_a_suite_injects_actually_change_the_data(self) -> None:
        """The assertion whose absence let a degenerate `sigma_r` hide.

        Every magnitude is `k * sigma_r`, so a `sigma_r` of roughly zero yields
        a suite of faults that are fully labelled, pass every base-rate and
        coverage check, and change no value by anything a detector could see.
        The suite would then score perfect recall against a detector that does
        nothing. Assert on the data, not only on the labels.
        """
        frame = _station_frame()

        result = build_suite(
            frame,
            suite=SUITES["dev"],
            scenarios=load_scenarios(),
            holdout=(),
        )

        for variable in ("temperature", "pressure", "humidity"):
            before = frame[variable].to_list()
            after = result.frame[variable].to_list()
            changed = [
                abs(a - b)
                for a, b in zip(before, after, strict=True)
                if a is not None and b is not None and a != b
            ]
            assert changed, f"no {variable} value was changed by any injection"
            assert max(changed) > 1e-6, (
                f"{variable} injections moved values by at most {max(changed):.2e}, "
                "which no detector could see"
            )
