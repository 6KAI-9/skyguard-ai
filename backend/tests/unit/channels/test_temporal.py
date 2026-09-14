"""Tests for Channel C -- temporal residual (ROADMAP §10.5).

§10.5: "per station, per variable, a LightGBM regressor predicting `x(t)` from lags
+ rolling + cyclic features. `residual = |x - x^|`, normalised by the station's
robust residual scale `sigma_r` from clean validation data." It is also §13's
primary corrector, so the prediction itself is part of the contract, not a
by-product.

A regressor can go wrong in ways a percentile-fitting channel cannot, and each
test below pins one of them:

1. **The target hour must not reach the model.** The feature library is causal
   in the §16.2 sense -- everything at `t` computable from data `<= t` -- which
   *includes* `x(t)` itself. A forecaster fed `temperature`, an unshifted rolling
   mean or `temperature_diff_1h` at `t` predicts `x(t)` by reading it, and every
   residual collapses to zero.
2. **No row may be predicted by a model that trained on it.** Every channel is
   fitted on `data/raw`, which covers the same years the suites are built over
   (ADR-0022). A threshold fitted that way is mildly optimistic; a regressor
   fitted that way has *memorised* the clean value of every row it later scores,
   so the residual on an injected row is simply the injection. The channel
   therefore cross-fits in contiguous blocks, and the test proves it by changing
   one block of the training record and showing that block's predictions do not
   move by a single bit.
3. **One sensor's history must not move another sensor's prediction.** §13.1
   wants three *independent* estimators; cross-variable reconstruction is the
   third one's job, and §12's attribution reads Channel C per variable.
4. **`sigma_r` comes from out-of-fold residuals** -- which is what "clean
   validation data" means when every row is someone's validation row.

Fixtures come from the project's own synthetic generator (§6.4), which carries
AR(1) synoptic noise. A perfectly periodic record would let a regressor look
flawless for the wrong reason -- the trap ADR-0017 and ADR-0027 already recorded.
"""

from __future__ import annotations

import datetime as dt
import itertools

import numpy as np
import polars as pl
import pytest
from polars.testing import assert_series_equal

from app.engine.channels.temporal import (
    CYCLIC_COLUMNS,
    FOLDS,
    TemporalChannel,
    model_inputs,
)
from app.engine.features import build_features
from app.engine.simulator.generator import generate_series
from app.faultlab.residual_scale import MAD_TO_SIGMA
from app.schemas.common import EvidenceChannel

STATION = "AWS-001"
DAYS = 120
SEED = 20260911
VARIABLES = ("temperature", "pressure", "humidity")


def _observations(days: int = DAYS) -> pl.DataFrame:
    return generate_series(STATION, days=days, seed=SEED)


def _with(
    observations: pl.DataFrame, variable: str, rows: pl.Expr, change: pl.Expr
) -> pl.DataFrame:
    """The same record with `variable` replaced by `change` on `rows`."""
    return observations.with_columns(
        pl.when(rows).then(change).otherwise(pl.col(variable)).alias(variable)
    )


@pytest.fixture(scope="module")
def clean_observations() -> pl.DataFrame:
    return _observations()


@pytest.fixture(scope="module")
def clean_features(clean_observations: pl.DataFrame) -> pl.DataFrame:
    return build_features(clean_observations)


@pytest.fixture(scope="module")
def fitted(clean_features: pl.DataFrame) -> TemporalChannel:
    channel = TemporalChannel()
    channel.fit(clean_features)
    return channel


def _row_index() -> pl.Expr:
    return pl.int_range(0, pl.len())


# ---------------------------------------------------------------------------
# the contract
# ---------------------------------------------------------------------------


def test_it_identifies_itself_in_the_frozen_contracts_vocabulary() -> None:
    assert TemporalChannel().channel is EvidenceChannel.TEMPORAL


def test_scoring_before_fitting_raises(clean_features: pl.DataFrame) -> None:
    with pytest.raises(RuntimeError, match="not been fitted"):
        TemporalChannel().score(clean_features)


def test_fitting_on_raw_observations_raises(clean_observations: pl.DataFrame) -> None:
    """A raw frame has no lag or rolling columns, so there is nothing to regress on."""
    with pytest.raises(ValueError, match="build_features"):
        TemporalChannel().fit(clean_observations)


def test_a_record_too_short_to_cross_fit_raises() -> None:
    """Forty hours in four blocks leaves the first block nothing to train on once
    the look-back purge after it is removed -- a model fitted on no rows is not a
    model, and silently falling back to an in-sample one is the leak."""
    short = build_features(generate_series(STATION, days=2, seed=SEED).head(40))
    with pytest.raises(ValueError, match="cross-fit"):
        TemporalChannel().fit(short)


# ---------------------------------------------------------------------------
# what the model may read
# ---------------------------------------------------------------------------


def test_the_value_being_predicted_never_reaches_its_own_prediction(
    fitted: TemporalChannel, clean_observations: pl.DataFrame, clean_features: pl.DataFrame
) -> None:
    """Break caught: any same-hour input -- the raw column, an unshifted rolling
    statistic, a first difference, the climatology z, a derived column at `t`."""
    row = 1500
    moved = build_features(
        _with(
            clean_observations,
            "temperature",
            _row_index() == row,
            pl.col("temperature") + 20.0,
        )
    )

    before = fitted.predict(clean_features)["temperature"]
    after = fitted.predict(moved)["temperature"]

    assert before[row] == after[row]
    # Vacuity guard: the very next hour reads this value as its first lag, so if
    # nothing downstream moved, the change never reached the model at all.
    assert before[row + 1] != after[row + 1]

    residual_before = fitted.score(clean_features).evidence["temperature_residual"][row]
    residual_after = fitted.score(moved).evidence["temperature_residual"][row]
    assert residual_after - residual_before == pytest.approx(20.0, abs=1e-9)


def test_one_sensors_history_never_moves_another_sensors_prediction(
    fitted: TemporalChannel, clean_observations: pl.DataFrame, clean_features: pl.DataFrame
) -> None:
    """Break caught: dew point or vapour pressure lags (both functions of RH) in
    the temperature model, or any other variable's columns at all."""
    rows = (_row_index() >= 1200) & (_row_index() < 1248)
    moved = build_features(
        _with(
            clean_observations,
            "humidity",
            rows,
            (pl.col("humidity") - 20.0).clip(lower_bound=5.0),
        )
    )

    assert_series_equal(
        fitted.predict(clean_features)["temperature"], fitted.predict(moved)["temperature"]
    )
    assert_series_equal(
        fitted.predict(clean_features)["pressure"], fitted.predict(moved)["pressure"]
    )
    # Vacuity guard: humidity's own model does read the change.
    assert not fitted.predict(clean_features)["humidity"].equals(fitted.predict(moved)["humidity"])


# ---------------------------------------------------------------------------
# cross-fitting -- no row is predicted by a model that saw it
# ---------------------------------------------------------------------------


def test_the_folds_partition_the_fitted_record(
    fitted: TemporalChannel, clean_features: pl.DataFrame
) -> None:
    """A gap between blocks would leave rows no fold model held out, and those
    would fall through to the model fitted on everything -- including them."""
    folds = fitted.reference.folds
    times = clean_features["time"]

    assert len(folds) == FOLDS
    assert folds[0][0] == times[0]
    assert folds[-1][1] == times[-1] + dt.timedelta(hours=1)
    for earlier, later in itertools.pairwise(folds):
        assert earlier[1] == later[0]
        assert earlier[0] < earlier[1]


@pytest.mark.parametrize("held_out", range(4))
def test_a_blocks_predictions_do_not_depend_on_that_blocks_training_values(
    held_out: int,
    fitted: TemporalChannel,
    clean_observations: pl.DataFrame,
    clean_features: pl.DataFrame,
) -> None:
    """The leakage test for a regressor fitted on the record it scores.

    Refit on a record whose temperature in one block is shifted by seven degrees.
    If the model that predicts that block excluded the block *and* the rows whose
    lags and rolling windows reach into it, its training set is byte-identical, so
    its predictions are too. Break caught: no cross-fitting, a missing or short
    purge, or in-span rows routed to the model fitted on everything.
    """
    start, end = fitted.reference.folds[held_out]
    in_block = (pl.col("time") >= start) & (pl.col("time") < end)
    altered = TemporalChannel()
    altered.fit(
        build_features(
            _with(clean_observations, "temperature", in_block, pl.col("temperature") + 7.0)
        )
    )

    mask = clean_features.select(in_block.alias("m"))["m"]
    original = fitted.predict(clean_features)["temperature"]
    changed = altered.predict(clean_features)["temperature"]

    assert_series_equal(original.filter(mask), changed.filter(mask))
    # Vacuity guard: every other block's model did train on the shifted values.
    assert not original.filter(~mask).equals(changed.filter(~mask))


def test_rows_beyond_the_fitted_record_are_still_predicted(
    clean_observations: pl.DataFrame,
) -> None:
    """Deployment scores hours the fit never saw. Those have no held-out block, so
    they must get the model fitted on everything, not silence."""
    channel = TemporalChannel()
    channel.fit(build_features(clean_observations.head(24 * 90)))

    later = channel.predict(build_features(clean_observations))["temperature"]
    beyond = later.slice(24 * 90)

    assert beyond.null_count() == 0
    assert bool(beyond.is_finite().all())


# ---------------------------------------------------------------------------
# normalisation
# ---------------------------------------------------------------------------


def test_the_score_is_the_saturated_residual_in_out_of_fold_sigmas(
    fitted: TemporalChannel, clean_features: pl.DataFrame
) -> None:
    """Every quantity re-derived by hand with numpy from the channel's predictions.

    `sigma_r` is `1.4826 * MAD` of the out-of-fold residuals on the fitted record;
    the scale is the clean 99.9th percentile of `|r| / sigma_r`, floored at
    Iglewicz and Hoaglin's 3.5; the observation's score is the largest of the
    three `z / (z + scale)`. Break caught: in-sample residuals, a standard
    deviation instead of a MAD, clipping instead of saturating, a mean instead of
    a maximum, or a missing floor.
    """
    output = fitted.score(clean_features)
    predictions = fitted.predict(clean_features)
    per_variable = []

    for variable in VARIABLES:
        observed = clean_features[variable].cast(pl.Float64).to_numpy()
        predicted = predictions[variable].cast(pl.Float64).to_numpy()
        assert_series_equal(
            predictions[variable], output.evidence[f"{variable}_prediction"], check_names=False
        )

        scored = np.isfinite(observed) & np.isfinite(predicted)
        residual = observed[scored] - predicted[scored]
        sigma = MAD_TO_SIGMA * np.median(np.abs(residual - np.median(residual)))
        z = np.abs(residual) / sigma
        scale = max(float(np.quantile(z, 0.999, method="linear")), 3.5)

        learned = fitted.reference.variables[variable]
        assert learned.sigma_r == pytest.approx(sigma, rel=1e-12)
        assert learned.scale == pytest.approx(scale, rel=1e-12)

        evidence_z = output.evidence[f"{variable}_residual_z"].to_numpy()
        np.testing.assert_allclose(evidence_z[scored], z, rtol=1e-12)

        full = np.full(observed.size, np.nan)
        full[scored] = z / (z + scale)
        per_variable.append(full)

    stacked = np.vstack(per_variable)
    any_scored = np.isfinite(stacked).any(axis=0)
    actual = output.score.cast(pl.Float64).to_numpy()
    np.testing.assert_allclose(actual[any_scored], np.nanmax(stacked[:, any_scored], axis=0))
    # Where no variable was scored the observation is silent, not zero.
    assert bool(np.isnan(actual[~any_scored]).all())
    assert bool((~any_scored).any())


def test_a_quiet_station_cannot_narrow_the_scale_below_the_published_cutoff(
    clean_observations: pl.DataFrame,
) -> None:
    """The floor, on a fixture where it must bind.

    Temperature here is a clock-driven cycle plus *uniform* noise on `[-a, a]`.
    Uniform noise has MAD `a/2`, so `sigma_r = 1.4826 * a/2` and no residual of the
    noise alone can exceed `a / sigma_r = 1 / 0.7413 = 1.35` robust sigmas -- far
    under Iglewicz and Hoaglin's 3.5, with room for the model's own error. A scale
    of anything but exactly 3.5 means the floor is gone, and a station this quiet
    would then saturate on ordinary variation. The generator's fixture above cannot
    show this: its AR(1) residuals are heavy-tailed enough to clear the floor.
    """
    rng = np.random.default_rng(SEED)
    hours = np.arange(clean_observations.height)
    quiet = clean_observations.with_columns(
        pl.Series(
            "temperature",
            25.0 + 5.0 * np.sin(2.0 * np.pi * hours / 24.0) + rng.uniform(-0.5, 0.5, hours.size),
        )
    )
    channel = TemporalChannel()
    channel.fit(build_features(quiet))

    assert channel.reference.variables["temperature"].scale == 3.5


def test_a_spike_outranks_every_clean_observation(
    fitted: TemporalChannel, clean_observations: pl.DataFrame, clean_features: pl.DataFrame
) -> None:
    """Twenty-five `sigma_r` against a scale of a few: `z / (z + scale)` sits well
    above anything the clean record's own residuals reach."""
    row = 2000
    sigma = fitted.reference.variables["temperature"].sigma_r
    spiked = build_features(
        _with(
            clean_observations,
            "temperature",
            _row_index() == row,
            pl.col("temperature") + 25.0 * sigma,
        )
    )

    clean_max = fitted.score(clean_features).score.max()
    assert isinstance(clean_max, float)
    spike_score = fitted.score(spiked).score[row]
    assert spike_score is not None
    assert spike_score > clean_max


# ---------------------------------------------------------------------------
# silence, and degenerate references
# ---------------------------------------------------------------------------


def test_a_row_with_no_history_is_neither_predicted_nor_scored(
    fitted: TemporalChannel, clean_features: pl.DataFrame
) -> None:
    """The first hour has no lag of anything. A prediction from the clock alone
    is a climatology guess, and scoring it would credit the channel with a
    judgement it had no evidence for."""
    output = fitted.score(clean_features)
    assert output.score[0] is None
    assert fitted.predict(clean_features)["temperature"][0] is None


def test_a_row_missing_any_of_its_lags_is_neither_predicted_nor_scored(
    fitted: TemporalChannel, clean_observations: pl.DataFrame
) -> None:
    """Partial history is not history.

    Hour 12 has five of its six lags; only the 24-hour one is absent. Its model
    still answers, but from inputs far thinner than the ones `sigma_r` was measured
    on, so its residual measures the missing input rather than the value -- and
    those residuals are large enough to inflate the fitted scale and to raise an
    alarm on the first clean hours after every gap. Hour 24 is the first with all
    six. After a one-hour gap at `g`, hours `g+1 .. g+24` each lack one lag and
    `g+25` is whole again.
    """
    gap = 1500
    gapped = build_features(
        _with(clean_observations, "temperature", _row_index() == gap, pl.lit(None, pl.Float64))
    )
    predicted = fitted.predict(gapped)["temperature"]
    residual_z = fitted.score(gapped).evidence["temperature_residual_z"]

    assert predicted[12] is None
    assert predicted[24] is not None
    for row in (gap + 1, gap + 6, gap + 24):
        assert predicted[row] is None
        assert residual_z[row] is None
    assert predicted[gap + 25] is not None
    assert residual_z[gap + 25] is not None


def test_a_missing_value_is_unscored_but_still_predicted(
    fitted: TemporalChannel, clean_observations: pl.DataFrame
) -> None:
    """No observation, no residual -- but the prediction is exactly what §13's
    corrector needs for that hour, so it must survive."""
    row = 1700
    gapped = build_features(
        _with(clean_observations, "temperature", _row_index() == row, pl.lit(None, pl.Float64))
    )
    output = fitted.score(gapped)

    assert output.evidence["temperature_residual_z"][row] is None
    assert fitted.predict(gapped)["temperature"][row] is not None
    # The other two sensors still speak for the observation.
    assert output.score[row] is not None


def test_a_variable_that_never_varied_in_the_clean_record_carries_no_evidence(
    clean_observations: pl.DataFrame,
) -> None:
    """A constant clean record gives `sigma_r = 0`. Dividing by it would make every
    later wobble infinitely anomalous and swamp the fusion; it scores 0.0, the
    same stance `saturate` takes on a zero scale (ADR-0020)."""
    flat = clean_observations.with_columns(pl.lit(1000.0).alias("pressure"))
    channel = TemporalChannel()
    channel.fit(build_features(flat))

    assert channel.reference.variables["pressure"].sigma_r == 0.0

    moved = build_features(_with(flat, "pressure", _row_index() == 2500, pl.col("pressure") + 30.0))
    z = channel.score(moved).evidence["pressure_residual_z"].drop_nulls()
    assert z.len() > 0
    assert bool((z == 0.0).all())


# ---------------------------------------------------------------------------
# §11.3's second layer — TreeSHAP over the forecaster (ADR-0037)
# ---------------------------------------------------------------------------


def test_the_attribution_is_exact_not_approximate(
    fitted: TemporalChannel, clean_features: pl.DataFrame
) -> None:
    """Contributions plus the base value must reconstruct the prediction.

    This identity is what "exact, not approximate" means, and asserting it is
    cheaper than trusting it. It is also, for free, the **routing** test: the
    prediction it reconstructs came through `_route`, so if the attribution had
    quietly explained a row with `full_model` while `_route` used a fold model,
    the two would not agree (ADR-0037 decision 2).
    """
    frame = clean_features.head(600)
    predicted = fitted.predict(frame)
    attributed = fitted.attribute(frame)

    for variable, attribution in attributed.items():
        expected = predicted[variable]
        checked = 0
        for index in range(frame.height):
            if expected[index] is None:
                continue
            contributions = attribution.contributions[index]
            assert contributions is not None
            total = sum(contributions.values()) + attribution.base_value
            assert total == pytest.approx(float(expected[index]), abs=1e-6)
            checked += 1
        assert checked > 0


def test_every_feature_is_named_in_the_order_the_matrix_uses(
    fitted: TemporalChannel, clean_features: pl.DataFrame
) -> None:
    """A names/columns mismatch would mislabel every attribution in the product
    while remaining perfectly self-consistent, so the two are pinned together."""
    frame = clean_features.head(300)
    for variable, attribution in fitted.attribute(frame).items():
        lags, rolling = model_inputs(variable)
        assert attribution.features == (*lags, *rolling, *CYCLIC_COLUMNS)
        scored = next(c for c in attribution.contributions if c is not None)
        assert tuple(scored) == attribution.features


def test_a_row_without_history_is_unattributed_rather_than_zeroed(
    fitted: TemporalChannel, clean_features: pl.DataFrame
) -> None:
    """A zero contribution is a measurement; an absent one is silence."""
    frame = clean_features.head(600)
    predicted = fitted.predict(frame)
    attributed = fitted.attribute(frame)

    for variable, attribution in attributed.items():
        silent = [i for i in range(frame.height) if predicted[variable][i] is None]
        assert silent, "the opening rows have no history and must be unscored"
        for index in silent:
            assert attribution.contributions[index] is None


def test_attribution_before_fit_is_refused(clean_features: pl.DataFrame) -> None:
    with pytest.raises(RuntimeError, match="has not been fitted"):
        TemporalChannel().attribute(clean_features.head(50))


def test_the_attribution_is_deterministic(
    fitted: TemporalChannel, clean_features: pl.DataFrame
) -> None:
    frame = clean_features.head(200)
    first = fitted.attribute(frame)
    second = fitted.attribute(frame)
    for variable in first:
        assert first[variable].contributions == second[variable].contributions
        assert first[variable].base_value == second[variable].base_value
