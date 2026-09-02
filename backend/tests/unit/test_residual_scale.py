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

import pytest

from app.faultlab.residual_scale import (
    MAD_TO_SIGMA,
    mad,
    residual_scale,
    robust_sigma,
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
