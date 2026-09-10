"""Tests for Channel D -- thermodynamic coherence (ROADMAP §10.4).

Channel D is the differentiator. Every other channel asks "is this value
unusual?"; D asks "do T, P and RH still agree with each other?", and that is the
only question that separates a sensor fault from genuine extreme weather.
Channel A's measured result (ADR-0022) is what makes this concrete rather than
rhetorical: A detects real extremes almost as readily as faults, because real
extremes *are* statistically extreme. No refitting closes that. A different
question does.

**The hard violation is tested against the pipeline, not against the roadmap's
phrasing.** §10.4 names `Td > T` as the impossible case. In this codebase that
comparison can never be true, and two independent mechanisms make sure of it:
`add_derived` clamps `td` to `t`, and it nulls the whole derived block when
`RH > 100`. A channel written to the roadmap's literal wording -- comparing the
`dew_point` column against `temperature` -- would therefore carry a term that
cannot fire on any input in the system. `test_the_derived_dew_point_column_can_
never_show_the_violation` is the guard against making that mistake later, and it
is the reason the channel reads raw `humidity` instead.

The equivalence it relies on is exact algebra, not an approximation:
`e = e_s(T)·RH/100`, so `Td > T` iff `e > e_s(T)` iff `RH > 100`.
"""

from __future__ import annotations

import datetime as dt
import logging
import math

import numpy as np
import polars as pl
import pytest

from app.engine.channels.coherence import (
    MAHALANOBIS_CHI2_CUTOFF,
    MINIMUM_COVARIANCE_SAMPLES,
    CoherenceChannel,
)
from app.engine.features import build_features
from app.schemas.common import EvidenceChannel

UTC = dt.UTC
START = dt.datetime(2024, 5, 1, tzinfo=UTC)


def _frame(
    *,
    humidity: list[float | None],
    delta_temperature: list[float | None] | None = None,
    delta_pressure: list[float | None] | None = None,
    delta_humidity: list[float | None] | None = None,
    delta_vapour_pressure: list[float | None] | None = None,
) -> pl.DataFrame:
    """A frame carrying exactly the columns Channel D reads.

    Built by hand so each view can be isolated. The column *names* are pinned
    separately against the real feature library, so a rename cannot leave these
    tests passing against a channel that no longer works on real data.
    """
    rows = len(humidity)
    zeros: list[float | None] = [0.0] * rows
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * rows,
            "time": [START + dt.timedelta(hours=index) for index in range(rows)],
            "humidity": humidity,
            "temperature_diff_1h": delta_temperature if delta_temperature is not None else zeros,
            "pressure_diff_1h": delta_pressure if delta_pressure is not None else zeros,
            "humidity_diff_1h": delta_humidity if delta_humidity is not None else zeros,
            "vapour_pressure_diff_1h": (
                delta_vapour_pressure if delta_vapour_pressure is not None else zeros
            ),
        },
        schema_overrides={
            "humidity": pl.Float64,
            "temperature_diff_1h": pl.Float64,
            "pressure_diff_1h": pl.Float64,
            "humidity_diff_1h": pl.Float64,
            "vapour_pressure_diff_1h": pl.Float64,
        },
    )


def _correlated_clean(rows: int = 400) -> pl.DataFrame:
    """Clean deltas in which `Δe` tracks `ΔT`, as real air-mass changes do.

    Vapour pressure and temperature move together in genuine weather: an air
    mass arrives and carries both. That correlation is precisely the structure a
    humidity-sensor fault breaks while leaving each variable's own range intact,
    so it is the structure the robust covariance has to learn.

    Deterministic, from a seeded generator, because PROP-05 requires a fixed
    seed to give byte-identical output.
    """
    rng = np.random.default_rng(20260911)
    delta_t = rng.normal(0.0, 1.0, rows)
    delta_e = 0.5 * delta_t + rng.normal(0.0, 0.01, rows)
    delta_p = rng.normal(0.0, 0.4, rows)
    delta_rh = rng.normal(0.0, 2.0, rows)

    return _frame(
        humidity=[50.0] * rows,
        delta_temperature=list(delta_t),
        delta_pressure=list(delta_p),
        delta_humidity=list(delta_rh),
        delta_vapour_pressure=list(delta_e),
    )


# ---------------------------------------------------------------------------
# the contract
# ---------------------------------------------------------------------------


def test_it_identifies_itself_in_the_frozen_contracts_vocabulary() -> None:
    assert CoherenceChannel().channel is EvidenceChannel.COHERENCE


def test_scoring_before_fitting_raises() -> None:
    """An unnormalised score is not a score -- the contract's rule, not a style."""
    with pytest.raises(RuntimeError, match="has not been fitted"):
        CoherenceChannel().score(_frame(humidity=[50.0]))


def test_fitting_on_a_frame_without_the_feature_columns_raises() -> None:
    """Raw observations passed where a feature frame was wanted."""
    raw = pl.DataFrame({"station_id": ["AWS-001"], "time": [START], "humidity": [50.0]})

    with pytest.raises(ValueError, match="build_features"):
        CoherenceChannel().fit(raw)


def test_the_score_is_bounded_and_the_output_is_the_contract_type() -> None:
    channel = CoherenceChannel()
    channel.fit(_correlated_clean())

    output = channel.score(
        _frame(humidity=[50.0, 105.0, None], delta_vapour_pressure=[0.1, 9e9, None])
    )

    assert output.channel is EvidenceChannel.COHERENCE
    scored = output.score.drop_nulls()
    assert scored.min() >= 0.0
    assert scored.max() <= 1.0


# ---------------------------------------------------------------------------
# the hard violation
# ---------------------------------------------------------------------------


def test_supersaturation_scores_exactly_one() -> None:
    """`RH > 100` is `Td > T`: impossible, not merely improbable.

    Exactly 1.0 rather than a saturating approach to it. §10.4 calls this a hard
    violation, and the number the fusion sees must say so without depending on
    how large the excess happened to be.
    """
    channel = CoherenceChannel()
    channel.fit(_correlated_clean())

    output = channel.score(_frame(humidity=[50.0, 100.5, 105.0]))

    assert output.score[1] == 1.0
    assert output.score[2] == 1.0


def test_a_humidity_of_exactly_one_hundred_is_not_a_violation() -> None:
    """Saturation is ordinary weather -- fog and monsoon cloud sit there for hours.

    The boundary matters: `>=` here would condemn the most common humid data in
    the record, which is the mistake `physics.dew_point` documents at its own
    saturation branch.
    """
    channel = CoherenceChannel()
    channel.fit(_correlated_clean())

    output = channel.score(_frame(humidity=[100.0]))

    assert output.score[0] != 1.0


def test_the_derived_dew_point_column_can_never_show_the_violation() -> None:
    """Why the channel reads raw humidity rather than the derived dew point.

    This is less a test of Channel D than a guard on its design. If a later
    change makes the channel compare `dew_point` against `temperature` -- which
    is what §10.4's wording literally says -- the hard-violation term becomes
    unreachable code, because `add_derived` nulls the derived block above
    `RH = 100` and clamps `td <= t` below it. The term would be silently dead
    rather than loudly wrong.
    """
    observations = pl.DataFrame(
        {
            "station_id": ["AWS-001"] * 3,
            "time": [START + dt.timedelta(hours=index) for index in range(3)],
            "temperature": [20.0, 20.0, 20.0],
            "pressure": [1000.0, 1000.0, 1000.0],
            "humidity": [50.0, 105.0, 50.0],
        }
    )
    built = build_features(observations)

    # The supersaturated row derives to nothing at all ...
    assert built["dew_point"][1] is None
    assert built["vapour_pressure"][1] is None
    # ... so `dew_point > temperature` is false on every row of every frame.
    exceeds = built.select(
        (pl.col("dew_point") > pl.col("temperature")).fill_null(value=False).any().alias("any")
    )["any"][0]
    assert exceeds is False


def test_the_hard_violation_wins_over_three_quiet_views() -> None:
    """A single impossible reading is not averaged away by three calm ones."""
    channel = CoherenceChannel()
    channel.fit(_correlated_clean())

    output = channel.score(
        _frame(humidity=[105.0], delta_temperature=[0.0], delta_vapour_pressure=[0.0])
    )

    assert output.score[0] == 1.0


# ---------------------------------------------------------------------------
# the |Δe| view
# ---------------------------------------------------------------------------


def test_delta_e_evidence_is_the_absolute_hourly_change_in_vapour_pressure() -> None:
    """§10.4 names `|Δe|`; the evidence must be that quantity, not a proxy."""
    channel = CoherenceChannel()
    channel.fit(_correlated_clean())

    output = channel.score(_frame(humidity=[50.0, 50.0], delta_vapour_pressure=[0.8, -0.8]))

    assert output.evidence["delta_e"][0] == pytest.approx(0.8)
    # Absolute: a fall in `e` is as incoherent as a rise of the same size.
    assert output.evidence["delta_e"][1] == pytest.approx(0.8)


def test_a_bigger_jump_in_vapour_pressure_scores_higher() -> None:
    channel = CoherenceChannel()
    channel.fit(_correlated_clean())

    output = channel.score(_frame(humidity=[50.0] * 2, delta_vapour_pressure=[0.5, 5.0]))

    assert output.score[1] > output.score[0]


def test_the_delta_e_scale_is_the_clean_percentile_and_carries_no_invented_floor() -> None:
    """§10.4: normalise `|Δe|` against the station's clean 99.9th percentile.

    Channel A floors each of its scales at a *published* cutoff, because each of
    its views is a dimensionless statistic with a conventional "interesting"
    value -- 3.5 modified sigmas, 1.5 IQRs, 3 sigma. `|Δe|` has no such cutoff:
    it is a physical magnitude in hPa, and any floor placed under it would be a
    number chosen rather than derived, which §1.1 forbids. A station whose clean
    `Δe` never moves is handled instead by `saturate`'s documented degenerate
    branch, which scores no evidence rather than infinite sensitivity.
    """
    channel = CoherenceChannel()
    clean = _correlated_clean()
    channel.fit(clean)

    expected = clean["vapour_pressure_diff_1h"].abs().quantile(0.999, interpolation="linear")
    assert channel.reference.delta_e_scale == pytest.approx(expected)


def test_a_station_whose_vapour_pressure_never_moves_scores_no_delta_e_evidence() -> None:
    """The degenerate clean frame: no spread means no evidence, never infinity."""
    channel = CoherenceChannel()
    channel.fit(_frame(humidity=[50.0] * 200))

    output = channel.score(_frame(humidity=[50.0], delta_vapour_pressure=[3.0]))

    assert output.score[0] == 0.0


# ---------------------------------------------------------------------------
# the robust Mahalanobis view -- the differentiator
# ---------------------------------------------------------------------------


def test_a_multivariate_only_anomaly_is_caught_that_no_single_delta_reveals() -> None:
    """The whole reason Channel D exists (§4, §10.4).

    Every individual delta here is unremarkable against its own clean spread --
    a channel looking at any one variable sees nothing. Only the *combination*
    is impossible: vapour pressure moves against temperature instead of with it,
    which is a humidity-sensor signature and not weather.

    The assertion is deliberately two-sided. It is not enough that the channel
    fires; the `|Δe|` view must stay quiet while it does, or the test would pass
    for the wrong reason and prove nothing about multivariate reasoning.
    """
    channel = CoherenceChannel()
    channel.fit(_correlated_clean())

    # ΔT = +1.0, one clean sigma. Δe = -0.5 where the air mass implies +0.5.
    incoherent = _frame(
        humidity=[50.0],
        delta_temperature=[1.0],
        delta_vapour_pressure=[-0.5],
    )
    output = channel.score(incoherent)

    delta_e_alone = output.evidence["delta_e"][0]
    assert delta_e_alone == pytest.approx(0.5)
    # 0.5 hPa sits well inside the clean |Δe| distribution, so that view is quiet.
    assert delta_e_alone < channel.reference.delta_e_scale
    # And yet the observation is scored as strongly incoherent.
    assert output.score[0] > 0.9


def test_a_coherent_row_scores_far_below_an_incoherent_one() -> None:
    """The same deltas, one on the air-mass relationship and one off it."""
    channel = CoherenceChannel()
    channel.fit(_correlated_clean())

    coherent = channel.score(
        _frame(humidity=[50.0], delta_temperature=[1.0], delta_vapour_pressure=[0.5])
    )
    incoherent = channel.score(
        _frame(humidity=[50.0], delta_temperature=[1.0], delta_vapour_pressure=[-0.5])
    )

    assert incoherent.score[0] > coherent.score[0]


def test_the_mahalanobis_floor_is_the_published_chi_squared_cutoff() -> None:
    """Derived, not chosen.

    Under multivariate normality the squared Mahalanobis distance over `p`
    variables is chi-squared with `p` degrees of freedom. For even `p` the
    survival function is closed-form -- `P(X > x) = exp(-x/2)·(1 + x/2)` at
    `p = 4` -- so the 99.9th-percentile cutoff is checked here by evaluating
    that identity rather than by quoting a table.
    """
    survival = math.exp(-MAHALANOBIS_CHI2_CUTOFF / 2.0) * (1.0 + MAHALANOBIS_CHI2_CUTOFF / 2.0)
    assert survival == pytest.approx(0.001, abs=1e-9)


def test_the_same_frame_scores_identically_twice() -> None:
    """PROP-05: a fitted channel is deterministic, `MinCovDet`'s seed included."""
    clean = _correlated_clean()
    probe = _frame(humidity=[50.0], delta_temperature=[1.0], delta_vapour_pressure=[-0.5])

    first = CoherenceChannel()
    first.fit(clean)
    second = CoherenceChannel()
    second.fit(clean)

    assert first.score(probe).score.to_list() == second.score(probe).score.to_list()


# ---------------------------------------------------------------------------
# the edges
# ---------------------------------------------------------------------------


def test_an_observation_with_nothing_readable_is_unscored() -> None:
    """`None` means "not scored", never `0.0` -- ADR-0016 §3's rule.

    Scoring a dead row zero would credit the channel with a correct rejection it
    never made.
    """
    channel = CoherenceChannel()
    channel.fit(_correlated_clean())

    output = channel.score(
        _frame(
            humidity=[None],
            delta_temperature=[None],
            delta_pressure=[None],
            delta_humidity=[None],
            delta_vapour_pressure=[None],
        )
    )

    assert output.score[0] is None


def test_a_second_fit_replaces_the_first_rather_than_accumulating() -> None:
    """Refitting is how one channel object moves between stations."""
    channel = CoherenceChannel()
    channel.fit(_correlated_clean())
    first_scale = channel.reference.delta_e_scale

    wider = _correlated_clean().with_columns(pl.col("vapour_pressure_diff_1h") * 10.0)
    channel.fit(wider)

    assert channel.reference.delta_e_scale == pytest.approx(first_scale * 10.0)


def test_it_reads_the_columns_the_feature_library_actually_emits() -> None:
    """The one test standing between this file and a library rename.

    Every other test here builds its frame by hand, so all of them would keep
    passing against a channel that no longer works on real data.
    """
    rows = 300
    observations = pl.DataFrame(
        {
            "station_id": ["AWS-001"] * rows,
            "time": [START + dt.timedelta(hours=index) for index in range(rows)],
            "temperature": [20.0 + 5.0 * ((index % 24) / 24.0) for index in range(rows)],
            "pressure": [1000.0 + (index % 7) * 0.3 for index in range(rows)],
            "humidity": [55.0 + (index % 13) * 0.7 for index in range(rows)],
        }
    )
    built = build_features(observations)

    channel = CoherenceChannel()
    channel.fit(built)
    output = channel.score(built)

    assert output.score.len() == rows


# ---------------------------------------------------------------------------
# the degenerate clean records -- every one of these must be loud, not silent
# ---------------------------------------------------------------------------


def test_a_clean_record_too_short_for_a_robust_covariance_leaves_the_view_silent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Below `2p + 1` rows the robust subset is no larger than `p` itself.

    The channel must still score -- the `|de|` view needs no covariance -- but
    the Mahalanobis view has to announce that it has gone quiet. A
    differentiating channel that stopped differentiating without saying so is
    the most expensive silent failure available here, because nothing downstream
    can tell the difference between "coherent" and "not looking".
    """
    channel = CoherenceChannel()
    short = _correlated_clean().head(MINIMUM_COVARIANCE_SAMPLES - 1)

    with caplog.at_level(logging.WARNING, logger="app.engine.channels.coherence"):
        channel.fit(short)

    assert channel.reference.covariance is None
    assert "the Mahalanobis view will be silent" in caplog.text

    # And it still scores, on the view that survives.
    output = channel.score(_frame(humidity=[50.0], delta_vapour_pressure=[9.0]))
    assert output.score[0] > 0.0
    assert "mahalanobis" not in output.evidence


def test_a_clean_record_with_no_rows_at_all_leaves_the_view_silent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The empty frame, which is the short-record case taken to its limit."""
    channel = CoherenceChannel()

    with caplog.at_level(logging.WARNING, logger="app.engine.channels.coherence"):
        channel.fit(_correlated_clean().head(0))

    assert channel.reference.covariance is None
    assert channel.reference.delta_e_scale == 0.0
    assert "the Mahalanobis view will be silent" in caplog.text


def test_a_clean_record_whose_vapour_pressure_never_reported_has_no_delta_e_scale() -> None:
    """A humidity sensor dead for the whole clean record.

    `_clean_percentile` has nothing to take a percentile of, and returns zero
    rather than raising or inventing one -- `saturate`'s degenerate branch then
    scores no evidence, which is the honest answer for a view with no reference.
    """
    rows = 200
    channel = CoherenceChannel()
    channel.fit(_frame(humidity=[50.0] * rows, delta_vapour_pressure=[None] * rows))

    assert channel.reference.delta_e_scale == 0.0


def test_a_degenerate_clean_cloud_is_reported_rather_than_used(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """`MinCovDet` warns instead of raising when the covariance is not full rank.

    The warning is the only signal its output is meaningless, so the channel
    turns warnings into errors around the fit rather than trusting pytest's
    `filterwarnings = error` to catch it -- that setting protects the tests, not
    the runtime path.
    """
    channel = CoherenceChannel()

    with caplog.at_level(logging.WARNING, logger="app.engine.channels.coherence"):
        channel.fit(_frame(humidity=[50.0] * 200))

    assert channel.reference.covariance is None
    assert "no robust covariance could be fitted" in caplog.text
