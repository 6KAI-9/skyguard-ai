"""Tests for `app.faultlab.residual_scale` — the `sigma_r` every injector scales by.

§9.1 is emphatic that fault magnitudes are drawn "**from the station's own
observed residual distribution**, not from arbitrary constants", and defines
`sigma_r` as the MAD-based robust scale of that station's *temporal-model*
residuals on clean data. The temporal model is P3; FaultLab is P2. So P2 needs
a `sigma_r` that does not exist yet.

The resolution (ADR-0015) is that injection takes `sigma_r` as an argument and
never computes it internally, plus a model-free estimator good enough to
parameterise P2's suites and replaceable at P3 without touching an injector.
These tests pin the estimator's behaviour on cases whose answer is known
analytically rather than by running the code and copying the output (§1.1).

Why the **second** difference. A temporal model predicts level and local
trend; what it leaves behind is roughly the unpredictable part. First
differences of an hourly weather series are dominated by the diurnal cycle — a
real signal a good model predicts — so `MAD(dx)` would overstate `sigma_r`
badly and inflate every injected fault. Second differences annihilate any
locally linear component, leaving the noise. For `x = s + e` with `s` locally
linear and `e` iid of scale `sigma`, `d2x` has variance `6 * sigma**2`, hence
the `sqrt(6)` divisor.
"""

from __future__ import annotations

import math
import random

import pytest

from app.faultlab.residual_scale import (
    MAD_TO_SIGMA,
    SEASONAL_PERIOD_HOURS,
    mad,
    residual_scale,
    robust_sigma,
    seasonal_persistence_residuals,
    seasonal_persistence_scale,
)


class TestMad:
    def test_is_the_median_of_absolute_deviations_from_the_median(self) -> None:
        """`[1,2,3,4,5]`: median 3, absolute deviations `[2,1,0,1,2]`, whose
        median is 1. Hand-computed, not read off a run.
        """
        assert mad([1.0, 2.0, 3.0, 4.0, 5.0]) == pytest.approx(1.0)

    def test_is_zero_for_a_constant_series(self) -> None:
        assert mad([7.0] * 9) == pytest.approx(0.0)

    def test_ignores_a_single_extreme_outlier(self) -> None:
        """The entire point of using MAD over standard deviation. Replacing one
        value of `[1,2,3,4,5]` with 1e6 leaves the median at 3 and the median
        absolute deviation at 1; the standard deviation would explode.
        """
        assert mad([1.0, 2.0, 3.0, 4.0, 1e6]) == pytest.approx(1.0)


class TestRobustSigma:
    def test_scales_mad_by_the_normal_consistency_constant(self) -> None:
        """`1.4826` is `1 / Phi^-1(0.75)`, the factor making MAD an unbiased
        estimator of sigma for normally distributed data. It is a published
        constant, not a tuned one.
        """
        assert robust_sigma([1.0, 2.0, 3.0, 4.0, 5.0]) == pytest.approx(MAD_TO_SIGMA)

    def test_the_consistency_constant_matches_its_definition(self) -> None:
        """Guards the constant itself against a transcription slip, by deriving
        it from the definition rather than trusting the literal.
        """
        from statistics import NormalDist

        assert pytest.approx(1.0 / NormalDist().inv_cdf(0.75), rel=1e-4) == MAD_TO_SIGMA


class TestResidualScale:
    def test_is_zero_for_a_perfectly_linear_ramp(self) -> None:
        """The defining property of the second difference: it annihilates any
        locally linear component. A noiseless ramp has no unpredictable part,
        so its residual scale is exactly zero.
        """
        assert residual_scale([float(i) for i in range(50)]) == pytest.approx(0.0)

    def test_is_zero_for_a_constant_series(self) -> None:
        assert residual_scale([12.5] * 50) == pytest.approx(0.0)

    def test_recovers_the_scale_of_known_injected_noise(self) -> None:
        """The estimator's actual job. A linear ramp plus iid noise of known
        scale must come back at roughly that scale — this is what makes
        `k * sigma_r` mean "k times the station's own unpredictability".

        The tolerance is wide because MAD on 400 points is itself noisy; the
        assertion that matters is the order of magnitude, not three decimals.
        A seeded generator keeps it reproducible.
        """
        import random

        rng = random.Random(20260903)
        sigma = 0.75
        series = [2.0 * i + rng.gauss(0.0, sigma) for i in range(400)]
        assert residual_scale(series) == pytest.approx(sigma, rel=0.25)

    def test_a_diurnal_cycle_is_almost_entirely_seen_through(self) -> None:
        """The reason this is not `MAD(dx)`, asserted against the closed form
        rather than a guessed bound.

        For `x = A sin(wt)`, the second difference is
        `-2A(1 - cos w) sin(w(t+1))`, a sinusoid of amplitude
        `2A(1 - cos w)`. The median of `|sin|` over uniform phase is
        `sin(pi/4)`, and the series median is zero by symmetry, so
        `sigma_r = MAD_TO_SIGMA * sin(pi/4) * 2A(1 - cos w) / sqrt(6)`.

        For a 24-sample daily cycle of amplitude 10 that is about 0.29 — a
        residual response of roughly 2.9 per cent of amplitude, not zero. The
        estimator is not blind to a smooth cycle, and pretending otherwise
        would be the kind of unstated assumption §1.1 exists to prevent.
        """
        amplitude, omega = 10.0, 2 * math.pi / 24.0
        cycle = [amplitude * math.sin(omega * h) for h in range(24 * 30)]

        expected = (
            MAD_TO_SIGMA
            * math.sin(math.pi / 4)
            * 2
            * amplitude
            * (1 - math.cos(omega))
            / math.sqrt(6)
        )
        assert residual_scale(cycle) == pytest.approx(expected, rel=1e-3)
        assert residual_scale(cycle) < 0.03 * amplitude

    def test_sees_through_a_diurnal_cycle_far_better_than_first_differences(self) -> None:
        """The comparison that justifies the choice. On the same noiseless
        cycle a first-difference estimator — `MAD_TO_SIGMA * MAD(dx) /
        sqrt(2)` — reports about 1.94, roughly 6.6 times larger, and every
        fault injected at that station would inherit the inflation.
        """
        amplitude, omega = 10.0, 2 * math.pi / 24.0
        cycle = [amplitude * math.sin(omega * h) for h in range(24 * 30)]

        first_differences = [cycle[i + 1] - cycle[i] for i in range(len(cycle) - 1)]
        first_difference_estimate = robust_sigma(first_differences) / math.sqrt(2)

        assert first_difference_estimate > 5 * residual_scale(cycle)

    def test_ignores_nulls_rather_than_treating_them_as_zero(self) -> None:
        """Real vendored data has gaps. A null read as 0.0 would look like a
        gigantic excursion and inflate sigma_r for the whole station.
        """
        clean = [float(i) for i in range(50)]
        gappy: list[float | None] = [*clean]
        gappy[10] = None
        gappy[30] = None
        assert residual_scale(gappy) == pytest.approx(residual_scale(clean), abs=1e-9)

    def test_refuses_a_series_too_short_to_estimate_from(self) -> None:
        """Returning a number from three points would be a fabricated
        parameter that then scales every fault injected at that station.
        """
        with pytest.raises(ValueError, match="at least"):
            residual_scale([1.0, 2.0, 3.0])

    def test_refuses_a_series_whose_scale_is_degenerate(self) -> None:
        """A station whose values never move gives `sigma_r = 0`, and every
        injected magnitude `k * sigma_r` would be zero — a fault suite of
        faults that change nothing, silently scoring perfect recall.
        """
        with pytest.raises(ValueError, match="degenerate"):
            residual_scale([5.0] * 50, allow_degenerate=False)


def _diurnal(hours: int, *, amplitude: float = 10.0, trend: float = 0.01) -> list[float]:
    """A linear trend plus a fixed 24-hour cycle, and nothing else.

    Deliberately not a pure sinusoid: two harmonics, so a test that passes here
    cannot be passing because the signal happened to be simple.
    """
    return [
        20.0
        + trend * hour
        + amplitude * math.sin(2 * math.pi * hour / 24.0)
        + 0.4 * amplitude * math.cos(4 * math.pi * hour / 24.0)
        for hour in range(hours)
    ]


class TestSeasonalPersistenceResiduals:
    """The one-step naive forecaster `x(t-1) + x(t-24) - x(t-25)`.

    Read aloud it is "carry the last hour forward, plus whatever yesterday did
    over this same hour". ADR-0017: it replaces the second-difference estimator
    because it annihilates strictly more of what a temporal model predicts.
    """

    def test_it_is_exact_on_a_linear_trend_plus_any_daily_cycle(self) -> None:
        """The algebra, and the entire reason this beats plain persistence.

        For `x(t) = a + b*t + s(t)` with `s` of period 24, the forecast is
        `(a + b(t-1) + s(t-1)) + (a + b(t-24) + s(t)) - (a + b(t-25) + s(t-1))`,
        and the `b` terms collapse because `-1 - 24 + 25 = 0` while the two
        `s(t-1)` cancel outright. The residual is identically zero for *any*
        24-periodic shape, not merely a sinusoid.

        Plain persistence leaves `s(t) - s(t-1)`, the whole hour-to-hour swing
        of the diurnal cycle, which is exactly the predictable signal §9.1 says
        must not be counted as unpredictability.
        """
        residuals = seasonal_persistence_residuals(_diurnal(96))

        assert residuals, "a 96-hour series must yield residuals"
        assert max(abs(value) for value in residuals) == pytest.approx(0.0, abs=1e-9)

    def test_plain_persistence_would_not_be_exact_on_the_same_series(self) -> None:
        """The contrast, measured rather than asserted. If first differences of
        this series were also near zero, the test above would prove nothing.
        """
        values = _diurnal(96)
        first_differences = [values[i] - values[i - 1] for i in range(1, len(values))]

        assert max(abs(value) for value in first_differences) > 1.0

    def test_a_residual_needs_all_four_of_its_lags(self) -> None:
        """A null does not merely drop one residual: it invalidates every
        window spanning it. Skipping rather than filling, because a null read
        as 0.0 is an enormous excursion that would inflate sigma_r outright.
        """
        values: list[float | None] = list(_diurnal(60))
        values[30] = None

        residuals = seasonal_persistence_residuals(values)

        # Lags 0, 1, 24 and 25 relative to t, so t in {30, 31, 54, 55} is lost.
        assert len(residuals) == (60 - 25) - 4

    def test_the_period_is_a_parameter_not_a_buried_24(self) -> None:
        """Hourly data makes the daily cycle 24 samples. Ten-minute data makes
        it 144, and a forecaster that assumed 24 would subtract four hours ago
        from now and call the difference noise.
        """
        assert SEASONAL_PERIOD_HOURS == 24

        every_third_hour = _diurnal(300)[::3]  # a 24-hour cycle is now 8 samples
        residuals = seasonal_persistence_residuals(every_third_hour, period=8)

        assert max(abs(value) for value in residuals) == pytest.approx(0.0, abs=1e-9)


class TestSeasonalPersistenceScale:
    """`sigma_r` from those residuals, with the differencing inflation removed."""

    def test_it_recovers_the_scale_of_iid_noise(self) -> None:
        """The residual of this forecaster on pure noise is
        `e(t) - e(t-1) - e(t-24) + e(t-25)`: four independent terms with unit
        coefficients, so its variance is `4 * sigma**2` and the divisor is 2.

        The expected value is the sigma the noise was generated with, not a
        number read off a run.
        """
        rng = random.Random(20260903)
        sigma = 2.5
        noise = [rng.gauss(0.0, sigma) for _ in range(6000)]

        assert seasonal_persistence_scale(noise) == pytest.approx(sigma, rel=0.06)

    def test_it_is_tighter_than_the_second_difference_estimator_on_diurnal_data(self) -> None:
        """The measured claim behind ADR-0017, on a series whose true noise
        scale is known because it was put there.

        Both estimators over-state sigma_r on a smooth cycle -- neither
        annihilates curvature entirely -- but the second difference leaves the
        cycle's curvature while this leaves nothing at all, so its answer is
        closer to the truth. Over-stating is the flattering direction: a larger
        sigma_r means larger injected faults, which are easier to catch.
        """
        rng = random.Random(20260903)
        sigma = 0.3
        signal = _diurnal(4000)
        series = [value + rng.gauss(0.0, sigma) for value in signal]

        seasonal = seasonal_persistence_scale(series)
        second_difference = residual_scale(series)

        assert abs(seasonal - sigma) < abs(second_difference - sigma)
        assert seasonal < second_difference

    def test_a_pure_signal_series_is_degenerate_and_can_be_refused(self) -> None:
        """Trend plus cycle and no noise gives residuals that are all zero, so
        sigma_r is zero, so every magnitude `k * sigma_r` is zero too -- a suite
        of faults that change nothing and score perfect recall against a
        detector that does nothing. Scenario building passes False.

        The fixture uses exactly-representable values (halves and integers)
        rather than `_diurnal`'s sinusoid. That is not a convenience: the check
        is for an exact zero, and a float sinusoid leaves residuals at the
        ~1e-16 level, so a sinusoidal fixture would be asserting something the
        estimator deliberately does not claim. ADR-0017 records the bound --
        degeneracy is detected exactly, and a station whose record were a
        perfect trend-plus-cycle to fifteen significant figures is not a thing
        real instruments produce.
        """
        cycle = [0.0, 2.5, 5.0, 7.5, 5.0, 2.5, 0.0, -2.5]
        exact = [20.0 + 0.5 * hour + cycle[hour % 8] for hour in range(400)]

        assert seasonal_persistence_residuals(exact, period=8) == [0.0] * (400 - 9)

        with pytest.raises(ValueError, match="degenerate"):
            seasonal_persistence_scale(exact, period=8, allow_degenerate=False)

    def test_too_few_usable_residuals_is_an_error_not_a_confident_answer(self) -> None:
        """One day of hourly data yields almost no residuals at this lag, and
        an estimate from a handful of them is noise about noise.
        """
        with pytest.raises(ValueError, match="at least"):
            seasonal_persistence_scale(_diurnal(40))

    def test_nulls_are_skipped_rather_than_read_as_zero(self) -> None:
        """A null filled with 0.0 is a 20-degree excursion in this fixture, and
        it would land in sigma_r as though the instrument had really done it.
        """
        rng = random.Random(20260903)
        sigma = 0.3
        clean = [value + rng.gauss(0.0, sigma) for value in _diurnal(3000)]
        gappy: list[float | None] = list(clean)
        for index in range(500, 560):
            gappy[index] = None

        assert seasonal_persistence_scale(gappy) == pytest.approx(
            seasonal_persistence_scale(clean), rel=0.15
        )
