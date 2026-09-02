"""Tests for `app.faultlab.injectors` — the nine injections of §9.1.

Every expected value here is derived from §9.1's own formulae by hand. An
injector that returns whatever it returns, checked against itself, would test
nothing (§1.1).

Two invariants cut across every injector and are asserted for all nine rather
than for a chosen few, because a single injector that quietly violates either
poisons every benchmark computed from its suite:

- **The input frame is never mutated.** §16.2 makes raw immutability a property
  of the whole system; here it is the difference between "the clean series" and
  "the clean series, silently faulted" for every later comparison.
- **The same seed gives byte-identical output** (§9.2, PROP-05). A scenario
  that cannot be replayed is not a fixture and cannot be a demo.
"""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from app.faultlab.injectors import (
    INJECTORS,
    FaultWindow,
    inject,
)
from app.schemas.common import FaultType, SeverityBand, Variable

SIGMA_R = 2.0
START = dt.datetime(2024, 6, 1, tzinfo=dt.UTC)


def _clean_frame(hours: int = 72, *, temperature: float = 25.0) -> pl.DataFrame:
    """A deliberately flat series, so any change is attributable to injection.

    Flatness is a test-fixture choice, not a claim about weather: it makes the
    injected magnitude readable directly off the output instead of having to be
    disentangled from a diurnal cycle.
    """
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * hours,
            "time": [START + dt.timedelta(hours=h) for h in range(hours)],
            "temperature": [temperature] * hours,
            "pressure": [1010.0] * hours,
            "humidity": [60.0] * hours,
        }
    )


def _window(start_hour: int = 24, duration_hours: int = 6) -> FaultWindow:
    return FaultWindow(
        start=START + dt.timedelta(hours=start_hour),
        end=START + dt.timedelta(hours=start_hour + duration_hours),
    )


def _value_at(frame: pl.DataFrame, hour: int, column: str = "temperature") -> float | None:
    return frame[column].to_list()[hour]


class TestEveryInjectorIsRegistered:
    def test_all_nine_fault_types_have_an_injector(self) -> None:
        """§9.1's taxonomy is nine rows. A missing injector would show up as a
        scenario suite that silently never exercises one fault type.
        """
        assert set(INJECTORS) == set(FaultType)
        assert len(INJECTORS) == 9


class TestSpike:
    def test_adds_k_sigma_to_exactly_one_sample(self) -> None:
        """§9.1: `x'(t0) = x(t0) + k*sigma_r`, single sample. SEVERE is `k=12`
        on §9.1's ladder, so with `sigma_r=2.0` the affected sample rises by
        exactly 24.0, from 25.0 to 49.0.
        """
        result = inject(
            _clean_frame(),
            fault_type=FaultType.SPIKE,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.SEVERE,
            window=_window(),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        assert _value_at(result.frame, 24) == pytest.approx(25.0 + 12 * SIGMA_R)

    def test_leaves_every_other_sample_untouched(self) -> None:
        result = inject(
            _clean_frame(),
            fault_type=FaultType.SPIKE,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.SEVERE,
            window=_window(),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        others = [v for i, v in enumerate(result.frame["temperature"].to_list()) if i != 24]
        assert others == [25.0] * 71

    @pytest.mark.parametrize(
        ("band", "k"),
        [
            (SeverityBand.MILD, 3),
            (SeverityBand.MODERATE, 6),
            (SeverityBand.SEVERE, 12),
            (SeverityBand.GROSS, 25),
        ],
    )
    def test_severity_bands_use_the_k_values_section_9_1_names(
        self, band: SeverityBand, k: int
    ) -> None:
        """§9.1's table: `k in {3, 6, 12, 25}` -> mild / moderate / severe /
        gross. These four numbers are the benchmark's whole severity axis.
        """
        from app.faultlab.injectors import SPIKE_K

        assert SPIKE_K[band] == k


class TestDrop:
    def test_subtracts_k_sigma_from_exactly_one_sample(self) -> None:
        """§9.1: `x'(t0) = x(t0) - k*sigma_r`, same bands as SPIKE. The sign is
        the entire difference, and getting it wrong makes DROP undetectable as
        distinct from SPIKE.
        """
        result = inject(
            _clean_frame(),
            fault_type=FaultType.DROP,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MILD,
            window=_window(),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        assert _value_at(result.frame, 24) == pytest.approx(25.0 - 3 * SIGMA_R)


class TestFrozen:
    def test_holds_the_last_valid_value_across_the_window(self) -> None:
        """§9.1: `x'(t) = x(t_last_valid)` for `t in [t0, t0+D]`. Held from the
        sample *before* the window — freezing to the window's own first value
        would be a no-op on a flat fixture and would hide the bug.
        """
        frame = _clean_frame()
        rising = frame.with_columns(
            pl.Series("temperature", [20.0 + 0.5 * h for h in range(frame.height)])
        )
        result = inject(
            rising,
            fault_type=FaultType.FROZEN,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MILD,
            window=_window(start_hour=24, duration_hours=3),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        held = 20.0 + 0.5 * 23
        assert _value_at(result.frame, 24) == pytest.approx(held)
        assert _value_at(result.frame, 26) == pytest.approx(held)
        assert _value_at(result.frame, 27) == pytest.approx(20.0 + 0.5 * 27)


class TestDrift:
    def test_rate_is_set_so_the_excursion_reaches_k_sigma_over_the_duration(self) -> None:
        """§9.1: `x'(t) = x(t) + r*(t - t0)`, with `r` chosen so the total
        excursion reaches `k*sigma_r` over `D`.

        Windows are half-open `[start, end)`, so `D` is exactly `end - start`
        and the last *affected* sample sits one step inside it. With `D = 12 h`
        and hourly data the excursion at hour 35 is `11/12` of the total; it
        would reach the full `k*sigma_r` at hour 36, which is the first
        untouched sample. Asserting both ends pins the rate and the boundary at
        once.
        """
        result = inject(
            _clean_frame(),
            fault_type=FaultType.DRIFT,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MODERATE,
            window=_window(start_hour=24, duration_hours=12),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        assert _value_at(result.frame, 35) == pytest.approx(25.0 + (11 / 12) * 6 * SIGMA_R)
        assert _value_at(result.frame, 36) == pytest.approx(25.0)

    def test_starts_from_zero_excursion_rather_than_stepping_at_the_first_sample(
        self,
    ) -> None:
        """A drift that begins with a jump is a CALIBRATION_OFFSET wearing a
        ramp. TM-07 depends on these being distinguishable.
        """
        result = inject(
            _clean_frame(),
            fault_type=FaultType.DRIFT,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MODERATE,
            window=_window(start_hour=24, duration_hours=12),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        assert _value_at(result.frame, 24) == pytest.approx(25.0)

    def test_ramps_linearly_rather_than_stepping(self) -> None:
        """A DRIFT that jumps is a CALIBRATION_OFFSET. TM-07 exists precisely
        because those two are confusable, so the shape must be right here.
        """
        result = inject(
            _clean_frame(),
            fault_type=FaultType.DRIFT,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MODERATE,
            window=_window(start_hour=24, duration_hours=12),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        half = _value_at(result.frame, 30)
        assert half == pytest.approx(25.0 + 0.5 * 6 * SIGMA_R)


class TestNoise:
    @pytest.mark.parametrize(("band", "m"), [(SeverityBand.MILD, 2), (SeverityBand.SEVERE, 10)])
    def test_multiplier_bands_match_section_9_1(self, band: SeverityBand, m: int) -> None:
        """§9.1: `m in {2, 5, 10}` — three multipliers for four bands, so the
        mapping is a decision the module must state, not invent silently.
        """
        from app.faultlab.injectors import NOISE_M

        assert NOISE_M[band] == m

    def test_perturbs_every_sample_in_the_window(self) -> None:
        result = inject(
            _clean_frame(),
            fault_type=FaultType.NOISE,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.SEVERE,
            window=_window(start_hour=24, duration_hours=6),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        inside = result.frame["temperature"].to_list()[24:30]
        assert all(value != 25.0 for value in inside)

    def test_leaves_samples_outside_the_window_exactly_alone(self) -> None:
        result = inject(
            _clean_frame(),
            fault_type=FaultType.NOISE,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.SEVERE,
            window=_window(start_hour=24, duration_hours=6),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        assert result.frame["temperature"].to_list()[:24] == [25.0] * 24
        assert result.frame["temperature"].to_list()[30:] == [25.0] * 42


class TestMissing:
    def test_nulls_the_named_variable_across_the_window(self) -> None:
        result = inject(
            _clean_frame(),
            fault_type=FaultType.MISSING,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MILD,
            window=_window(start_hour=24, duration_hours=3),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        assert result.frame["temperature"].to_list()[24:27] == [None, None, None]

    def test_leaves_the_other_variables_present(self) -> None:
        """MISSING is one variable absent; COMMUNICATION is all of them. If
        MISSING nulled everything, TM-09's "one alert, not three" distinction
        would be untestable.
        """
        result = inject(
            _clean_frame(),
            fault_type=FaultType.MISSING,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MILD,
            window=_window(start_hour=24, duration_hours=3),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        assert result.frame["pressure"].to_list()[24:27] == [1010.0] * 3


class TestCommunication:
    def test_nulls_every_measured_variable_at_once(self) -> None:
        """§9.1: all variables absent, no heartbeat."""
        result = inject(
            _clean_frame(),
            fault_type=FaultType.COMMUNICATION,
            variable=None,
            severity=SeverityBand.MILD,
            window=_window(start_hour=24, duration_hours=6),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        for column in ("temperature", "pressure", "humidity"):
            assert result.frame[column].to_list()[24:30] == [None] * 6

    def test_refuses_to_name_a_variable(self) -> None:
        """The frozen contract's own validator refuses this on the API side;
        the injector must not be more permissive than the wire format.
        """
        with pytest.raises(ValueError, match="COMMUNICATION"):
            inject(
                _clean_frame(),
                fault_type=FaultType.COMMUNICATION,
                variable=Variable.TEMPERATURE,
                severity=SeverityBand.MILD,
                window=_window(),
                sigma_r=SIGMA_R,
                seed=1000,
            )


class TestCalibrationOffset:
    def test_applies_a_permanent_step_from_the_window_start(self) -> None:
        """§9.1: `x'(t) = x(t) + c` step, **permanent**. Permanence is the
        defining property — an offset that ends is a DRIFT-shaped bump, and
        §9.1 calls this the most common real AWS failure precisely because it
        persists and looks locally normal.
        """
        result = inject(
            _clean_frame(),
            fault_type=FaultType.CALIBRATION_OFFSET,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MODERATE,
            window=_window(start_hour=24, duration_hours=6),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        from app.faultlab.injectors import CALIBRATION_C

        expected = 25.0 + CALIBRATION_C[SeverityBand.MODERATE] * SIGMA_R
        assert _value_at(result.frame, 24) == pytest.approx(expected)
        assert _value_at(result.frame, 71) == pytest.approx(expected)

    def test_c_bands_match_section_9_1(self) -> None:
        """§9.1: `c in {1, 3, 8}*sigma_r`."""
        from app.faultlab.injectors import CALIBRATION_C

        assert sorted(set(CALIBRATION_C.values())) == [1, 3, 8]


class TestMultivariate:
    def test_makes_vapour_pressure_jump_while_temperature_holds(self) -> None:
        """§9.1's hardest injection, and §10.4's differentiator.

        §9.1 offers two examples: "hold T, force RH so derived `Td > T`", or
        "shift T so derived `e` jumps 3x". **The first is unreachable in this
        schema** and the second is implemented. `Td` here is always *derived*
        from `(T, RH)` — `ObservedValues` never carries an ingested dew point
        (§6.5, and `qc_layer0.evaluate_psychrometric`'s own docstring) — so
        `Td > T` requires `RH > 100`, which is a plain §10.1 range violation
        that Layer 0 catches without any multivariate reasoning at all. An
        injection catchable by a range check would not exercise the coherence
        channel it exists to test.

        So the injection holds T and P and moves RH alone, making the derived
        vapour pressure `e` jump by a set factor. That is genuinely
        multivariate: `e` is an air-mass property that does not triple in an
        hour without the temperature moving, yet every individual value stays
        comfortably in range and no single-variable check can see it.
        ADR-0015 records the divergence from §9.1's wording.
        """
        from app.engine.physics import vapour_pressure
        from app.engine.units import HUMIDITY_RANGE_PERCENT, TEMPERATURE_RANGE_CELSIUS

        clean = _clean_frame()
        result = inject(
            clean,
            fault_type=FaultType.MULTIVARIATE,
            variable=Variable.HUMIDITY,
            severity=SeverityBand.GROSS,
            window=_window(start_hour=24, duration_hours=3),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        temperature = _value_at(result.frame, 24)
        humidity = _value_at(result.frame, 24, "humidity")
        assert temperature is not None and humidity is not None

        # Individually unremarkable: no range check can flag either value.
        low, high = HUMIDITY_RANGE_PERCENT
        assert low < humidity <= high
        t_low, t_high = TEMPERATURE_RANGE_CELSIUS
        assert t_low <= temperature <= t_high

        # Temperature and pressure are untouched — the inconsistency is joint.
        assert temperature == pytest.approx(25.0)
        assert _value_at(result.frame, 24, "pressure") == pytest.approx(1010.0)

        # But the derived air-mass property has moved by the full factor.
        from app.faultlab.injectors import MULTIVARIATE_E_FACTOR

        factor = MULTIVARIATE_E_FACTOR[SeverityBand.GROSS]
        before = vapour_pressure(25.0, 60.0)
        after = vapour_pressure(temperature, humidity)
        assert after == pytest.approx(before / factor) or after == pytest.approx(before * factor)

    def test_keeps_humidity_in_range_by_moving_e_downward_when_up_would_overflow(
        self,
    ) -> None:
        """A tripling of `e` from 60 per cent RH would need 180 per cent, which
        is a range violation and therefore the wrong test. The injector drops
        `e` by the factor instead — deterministically, not randomly, so the
        scenario stays reproducible.
        """
        result = inject(
            _clean_frame(),
            fault_type=FaultType.MULTIVARIATE,
            variable=Variable.HUMIDITY,
            severity=SeverityBand.GROSS,
            window=_window(start_hour=24, duration_hours=3),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        humidity = _value_at(result.frame, 24, "humidity")
        assert humidity is not None
        assert humidity == pytest.approx(20.0)


class TestCrossCuttingInvariants:
    """Asserted for all nine, because one injector violating either would
    poison every benchmark computed from its suite.
    """

    @pytest.mark.parametrize("fault_type", list(FaultType))
    def test_the_input_frame_is_never_mutated(self, fault_type: FaultType) -> None:
        frame = _clean_frame()
        before = frame.clone()
        inject(
            frame,
            fault_type=fault_type,
            variable=None if fault_type is FaultType.COMMUNICATION else Variable.TEMPERATURE,
            severity=SeverityBand.MODERATE,
            window=_window(),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        assert frame.equals(before)

    @pytest.mark.parametrize("fault_type", list(FaultType))
    def test_the_same_seed_reproduces_byte_identical_output(self, fault_type: FaultType) -> None:
        """§9.2 and PROP-05. Asserted on the serialised bytes, not on a frame
        comparison, because that is the literal claim: scenario + seed produces
        a byte-identical artefact.
        """
        kwargs = {
            "fault_type": fault_type,
            "variable": None if fault_type is FaultType.COMMUNICATION else Variable.TEMPERATURE,
            "severity": SeverityBand.MODERATE,
            "window": _window(),
            "sigma_r": SIGMA_R,
            "seed": 1234,
        }
        first = inject(_clean_frame(), **kwargs)  # type: ignore[arg-type]
        second = inject(_clean_frame(), **kwargs)  # type: ignore[arg-type]
        assert first.frame.serialize() == second.frame.serialize()

    def test_a_different_seed_changes_a_stochastic_injection(self) -> None:
        """The other half of the determinism claim. If NOISE ignored the seed
        entirely it would also be "reproducible", and the test above would pass
        for the wrong reason.
        """
        kwargs = {
            "fault_type": FaultType.NOISE,
            "variable": Variable.TEMPERATURE,
            "severity": SeverityBand.SEVERE,
            "window": _window(),
            "sigma_r": SIGMA_R,
        }
        first = inject(_clean_frame(), seed=1, **kwargs)  # type: ignore[arg-type]
        second = inject(_clean_frame(), seed=2, **kwargs)  # type: ignore[arg-type]
        assert first.frame.serialize() != second.frame.serialize()

    @pytest.mark.parametrize("fault_type", list(FaultType))
    def test_every_injection_reports_the_rows_it_touched(self, fault_type: FaultType) -> None:
        """The label's `t_start`/`t_end` come from here. An injector that
        changed rows it did not report would produce ground truth that is
        wrong in the detector's favour or against it — either way, a benchmark
        measuring the wrong thing.
        """
        result = inject(
            _clean_frame(),
            fault_type=fault_type,
            variable=None if fault_type is FaultType.COMMUNICATION else Variable.TEMPERATURE,
            severity=SeverityBand.MODERATE,
            window=_window(),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        assert result.affected_rows > 0
        assert result.first_affected is not None
        assert result.last_affected is not None
        assert result.first_affected <= result.last_affected

    @pytest.mark.parametrize("fault_type", [FaultType.SPIKE, FaultType.DROP])
    def test_a_single_sample_fault_reports_exactly_one_row(self, fault_type: FaultType) -> None:
        """Regression. This originally reported the whole requested window, so
        a six-hour window around a one-sample spike labelled five clean
        observations as faulted. Every one of those would then have scored as a
        miss, quietly depressing recall for a detector that was entirely
        correct — the exact class of error §9.2 makes label completeness a gate
        for, invisible in the metric it corrupts.
        """
        result = inject(
            _clean_frame(),
            fault_type=fault_type,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MODERATE,
            window=_window(start_hour=24, duration_hours=6),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        assert result.affected_rows == 1
        assert result.first_affected == result.last_affected

    def test_a_permanent_fault_reports_every_row_to_the_end_of_the_series(self) -> None:
        """The mirror of the above. A CALIBRATION_OFFSET labelled only over its
        six-hour window would leave the whole faulted tail marked clean, and
        every correct detection there would score as a false alarm.
        """
        frame = _clean_frame(hours=72)
        result = inject(
            frame,
            fault_type=FaultType.CALIBRATION_OFFSET,
            variable=Variable.TEMPERATURE,
            severity=SeverityBand.MODERATE,
            window=_window(start_hour=24, duration_hours=6),
            sigma_r=SIGMA_R,
            seed=1000,
        )
        assert result.affected_rows == 72 - 24
        assert result.last_affected == frame["time"].to_list()[-1]
