"""Tests for Channel E -- persistence/context (ROADMAP §10.5).

Channel E exists because of a measurement, not a plan. ADR-0024 showed Channel D
is structurally blind to two fault types: `FROZEN`, because a stuck sensor emits
deltas of exactly zero and zero is *perfectly coherent*, and `MISSING`, because a
sensor reporting nothing emits no deltas at all. Those are precisely the faults
run-lengths, variance collapse and missing-run length see, and this channel is
where they are seen.

**The one thing this channel must not do.** §10.5 hands Channel E a deliberate
ambiguity: persistence *raises* suspicion for drift and *lowers* it for genuine
extreme weather -- a real heatwave is persistent too. **Channel E must not
resolve that tension.** It emits raw persistence evidence; the extreme-event
guard (§11.2, P5) decides what the evidence means. Resolving it here would
quietly pre-empt the guard, which is one of the three things §17.2 never cuts.
`test_it_never_conditions_one_variables_evidence_on_another` is what holds that
line: the same level shift, once with the other variables moving coherently with
it and once without, must produce identical *temperature* evidence. Channel D is
the channel allowed to tell those two cases apart.

**What the feature library actually emits, verified rather than assumed.**
During a missing run `{variable}_identical_run` and `{variable}_rollstd_{w}h`
are both null -- so the missing-run view is the *only* view that can score a
missing observation, and Channel E must therefore score rows on which every
measurement is null. That is the opposite of Channel D's rule and it is the
whole point of the channel.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl
import pytest

from app.engine.channels.persistence import (
    COLLAPSE_PERCENTILE,
    CUSUM_DECISION_INTERVAL,
    CUSUM_SLACK,
    IDENTICAL_REPETITION_FLOOR,
    MISSING_RUN_FLOOR,
    PersistenceChannel,
)
from app.engine.features import build_features
from app.engine.simulator.generator import generate_series
from app.schemas.common import EvidenceChannel

UTC = dt.UTC
START = dt.datetime(2024, 5, 1, tzinfo=UTC)

#: A benign rolling standard deviation for the variables a test is not exercising.
QUIET = 1.0

#: The clean record's climatology z for every variable: a period-four pattern with
#: mean zero, unit spread, and **zero lag-one covariance** over whole periods
#: (`1·1 + 1·(-1) + (-1)·(-1) + (-1)·1 = 0`). So the fitted AR coefficient is
#: essentially zero, the innovation standard deviation essentially one, and the
#: whitened chart reduces to the classic chart on `z` itself -- which is what lets
#: the CUSUM tests below state their expected values by hand.
CLEAN_Z_PATTERN = (1.0, 1.0, -1.0, -1.0)

#: CUSUM expectations below are hand-computed for `phi = 0`, `sigma = 1`. The fixture
#: gives those to within edge effects of a few parts in a thousand.
CHART = 2e-2


def _frame(
    *,
    temperature: list[float | None],
    identical_run: list[int | None] | None = None,
    missing_run: list[int | None] | None = None,
    rollstd_3h: list[float | None] | None = None,
    rollstd_24h: list[float | None] | None = None,
    climatology_z: list[float | None] | None = None,
    pressure_z: list[float | None] | None = None,
    humidity_z: list[float | None] | None = None,
) -> pl.DataFrame:
    """A frame carrying exactly the columns Channel E reads.

    Only `temperature` is under test unless `pressure_z`/`humidity_z` are given.
    Every climatology z not supplied sits at zero -- the clean mean -- where the
    whitened residual is zero and the CUSUM view says nothing, so any score the
    channel returns is attributable to temperature. The column *names* are pinned
    separately against the real feature library.
    """
    rows = len(temperature)
    frame: dict[str, list[object]] = {
        "station_id": ["AWS-001"] * rows,
        "time": [START + dt.timedelta(hours=index) for index in range(rows)],
    }
    overrides: dict[str, pl.DataType] = {}

    for variable, values, z in (
        ("temperature", temperature, climatology_z),
        ("pressure", [1000.0] * rows, pressure_z),
        ("humidity", [55.0] * rows, humidity_z),
    ):
        under_test = variable == "temperature"
        frame[variable] = list(values)
        frame[f"{variable}_climatology_z"] = list(z) if z is not None else [0.0] * rows
        overrides[f"{variable}_climatology_z"] = pl.Float64
        frame[f"{variable}_identical_run"] = (
            list(identical_run) if under_test and identical_run is not None else [1] * rows
        )
        frame[f"{variable}_missing_run"] = (
            list(missing_run) if under_test and missing_run is not None else [0] * rows
        )
        frame[f"{variable}_rollstd_3h"] = (
            list(rollstd_3h) if under_test and rollstd_3h is not None else [QUIET] * rows
        )
        frame[f"{variable}_rollstd_24h"] = (
            list(rollstd_24h) if under_test and rollstd_24h is not None else [QUIET] * rows
        )
        overrides[variable] = pl.Float64
        overrides[f"{variable}_identical_run"] = pl.Int64
        overrides[f"{variable}_missing_run"] = pl.Int64
        overrides[f"{variable}_rollstd_3h"] = pl.Float64
        overrides[f"{variable}_rollstd_24h"] = pl.Float64

    return pl.DataFrame(frame, schema_overrides=overrides)


def _clean(rows: int = 400) -> pl.DataFrame:
    """A clean record: a diurnal temperature cycle, no repeats, no gaps.

    Deterministic, because PROP-05 requires a fixed input to give byte-identical
    output. The cycle never repeats a value exactly, so clean identical-run
    evidence is zero throughout and the fitted scale falls back to its floor --
    which is the case a floor exists for.

    **The rolling spread deliberately varies.** An earlier version of this
    fixture held it constant, which made the clean distribution's low tail and
    its middle the same number -- so
    `test_an_ordinary_quiet_window_is_not_variance_collapse` asserted a
    distinction the fixture was structurally incapable of exhibiting, and failed
    against correct code. A collapse reference is only meaningful against a
    distribution that has two ends.
    """
    temperature = [20.0 + 5.0 * ((index % 24) / 24.0) + 0.01 * (index % 7) for index in range(rows)]
    spread = [QUIET * (0.5 + (index % 16) / 16.0 * 1.5) for index in range(rows)]
    # Every variable's climatology z is live -- a non-zero innovation spread -- so
    # no CUSUM view is silenced by a degenerate reference, yet each is silent on
    # a probe frame that parks its z at zero.
    z = [CLEAN_Z_PATTERN[index % len(CLEAN_Z_PATTERN)] for index in range(rows)]
    return _frame(
        temperature=temperature,
        rollstd_3h=spread,
        rollstd_24h=spread,
        climatology_z=z,
        pressure_z=z,
        humidity_z=z,
    )


def _fitted() -> PersistenceChannel:
    channel = PersistenceChannel()
    channel.fit(_clean())
    return channel


# ---------------------------------------------------------------------------
# the contract
# ---------------------------------------------------------------------------


def test_it_identifies_itself_in_the_frozen_contracts_vocabulary() -> None:
    assert PersistenceChannel().channel is EvidenceChannel.PERSISTENCE


def test_scoring_before_fitting_raises() -> None:
    with pytest.raises(RuntimeError, match="has not been fitted"):
        PersistenceChannel().score(_frame(temperature=[20.0]))


def test_fitting_on_a_frame_without_the_feature_columns_raises() -> None:
    """Raw observations passed where a feature frame was wanted."""
    raw = pl.DataFrame({"station_id": ["AWS-001"], "time": [START], "temperature": [20.0]})

    with pytest.raises(ValueError, match="build_features"):
        PersistenceChannel().fit(raw)


def test_the_score_is_bounded_and_the_output_is_the_contract_type() -> None:
    channel = _fitted()

    output = channel.score(
        _frame(
            temperature=[20.0, None, 20.0],
            identical_run=[1, None, 9999],
            missing_run=[0, 9999, 0],
            rollstd_3h=[QUIET, None, 0.0],
        )
    )

    assert output.channel is EvidenceChannel.PERSISTENCE
    scored = output.score.drop_nulls()
    assert scored.min() >= 0.0
    assert scored.max() <= 1.0


# ---------------------------------------------------------------------------
# FROZEN -- the first gap Channel D cannot see
# ---------------------------------------------------------------------------


def test_a_frozen_sensor_is_caught_by_the_identical_run_view() -> None:
    """The fault Channel D is blind to, because zero deltas are perfectly coherent."""
    channel = _fitted()

    # A six-hour hold: the run climbs to seven, counting the first value.
    output = channel.score(
        _frame(temperature=[21.0] * 7, identical_run=[1, 2, 3, 4, 5, 6, 7], rollstd_3h=[QUIET] * 7)
    )

    assert output.score[6] > output.score[0]
    assert output.score[6] > 0.5


def test_a_fresh_value_carries_no_identical_run_evidence() -> None:
    """A run of one is not a repetition; every observation is a run of at least one.

    Scoring it as evidence would put a floor under every clean row in the record,
    which is how a channel comes to look sensitive while saying nothing.

    The climatology z is left at zero so the CUSUM view is silent and the score is
    attributable to the run-length view alone. Asserting `score == 0` against an
    arbitrary deviation tested the sum of four views while claiming to test one --
    and it failed against correct code, because a real deviation legitimately
    moves CUSUM.
    """
    channel = _fitted()

    output = channel.score(_frame(temperature=[20.0], identical_run=[1]))

    # Silence the other views *first*, so the final assertion means what it says.
    assert output.evidence["temperature_cusum"][0] == 0.0
    assert output.evidence["temperature_missing_run"][0] == 0.0
    assert output.evidence["temperature_repetitions"][0] == 0.0
    assert output.score[0] == 0.0


def test_the_identical_run_evidence_counts_repetitions_not_members() -> None:
    channel = _fitted()

    output = channel.score(_frame(temperature=[20.0] * 3, identical_run=[1, 2, 3]))

    assert output.evidence["temperature_repetitions"].to_list() == [0.0, 1.0, 2.0]


def test_variance_collapse_catches_a_sensor_that_dithers_without_repeating_exactly() -> None:
    """The near-frozen case the identical-run view misses by construction.

    A sensor stuck at 21.0 but dithering in its last digit never repeats a value
    exactly, so `identical_run` stays at one forever. Its rolling spread still
    collapses, which is the evidence §10.5 asks for separately and the reason
    both views exist.
    """
    channel = _fitted()

    output = channel.score(
        _frame(
            temperature=[21.0, 21.001, 21.0, 21.001],
            identical_run=[1, 1, 1, 1],
            rollstd_3h=[QUIET, 0.0005, 0.0005, 0.0005],
        )
    )

    assert output.evidence["temperature_repetitions"][3] == 0.0
    assert output.score[3] > 0.5


def test_an_ordinary_quiet_window_is_not_variance_collapse() -> None:
    """A calm night is not a fault.

    The reference is the clean distribution's low tail, not its middle, so a
    window merely below average scores nothing. A channel that fired on
    below-average variability would fire on half the record.

    The clean spread here runs from `0.5·QUIET` to roughly `2·QUIET`, so
    `0.6·QUIET` is genuinely below average and still comfortably above the low
    tail -- which is the only configuration in which this assertion carries
    information. The climatology z is left at zero for the same reason as above:
    to leave the collapse view as the only one that could speak.
    """
    channel = _fitted()

    output = channel.score(_frame(temperature=[20.0], rollstd_3h=[QUIET * 0.6]))

    assert output.evidence["temperature_collapse_3h"][0] == 0.0
    assert output.score[0] == 0.0


# ---------------------------------------------------------------------------
# MISSING -- the second gap, and the rule it inverts
# ---------------------------------------------------------------------------


def test_a_missing_run_is_scored_even_though_every_measurement_is_null() -> None:
    """The rule Channel E deliberately inverts.

    Channel D returns `None` for an observation with nothing readable, because it
    genuinely had nothing to say. Channel E *does* have something to say about
    exactly that row: the absence is the evidence. During a missing run the
    library leaves `identical_run` and `rollstd` null, so this view is the only
    one that can speak, and if it stayed silent too the `MISSING` fault type
    would be invisible to the entire channel set.
    """
    channel = _fitted()

    output = channel.score(
        _frame(
            temperature=[None, None, None],
            identical_run=[None, None, None],
            missing_run=[1, 2, 3],
            rollstd_3h=[None, None, None],
            rollstd_24h=[None, None, None],
        )
    )

    assert output.score[0] is not None
    assert output.score[2] > 0.0


def test_a_longer_gap_scores_higher_than_a_shorter_one() -> None:
    channel = _fitted()

    output = channel.score(
        _frame(
            temperature=[None, None],
            identical_run=[None, None],
            missing_run=[1, 12],
            rollstd_3h=[None, None],
            rollstd_24h=[None, None],
        )
    )

    assert output.score[1] > output.score[0]


def test_an_observed_row_carries_no_missing_evidence() -> None:
    channel = _fitted()

    output = channel.score(_frame(temperature=[20.0], missing_run=[0]))

    assert output.evidence["temperature_missing_run"][0] == 0.0


# ---------------------------------------------------------------------------
# CUSUM -- sustained shifts, and what it must ignore
# ---------------------------------------------------------------------------


def test_the_whitening_is_learned_from_the_climatology_z_not_the_raw_value() -> None:
    """Fit and score must read the same input, or the chart whitens one series with
    another's parameters.

    Hand-derived from `CLEAN_Z_PATTERN` = `1, 1, -1, -1`: mean zero; lag-one
    products `1, -1, 1, -1` summing to zero, so the AR coefficient is zero; and
    with no whitening to do, the innovations are the pattern itself, whose sample
    standard deviation is one to within the `n / (n - 1)` correction. Fitted on
    the raw temperature instead, the mean would sit near 22 degC.
    """
    learned = _fitted().reference["temperature"]

    assert learned.z_mean == pytest.approx(0.0, abs=CHART)
    assert learned.ar_coefficient == pytest.approx(0.0, abs=CHART)
    assert learned.innovation_std == pytest.approx(1.0, rel=CHART)


def test_cusum_accumulates_a_sustained_shift_by_hand() -> None:
    """The chart's recursion, with every expected value computed by hand.

    With the fixture's `phi = 0`, `sigma = 1`, a sustained whitened residual of 2
    adds `2 - k = 1.5` per hour: `0, 1.5, 3.0, ...`, reaching `1.5 · 29` at row 29.
    Row 0 has no predecessor, so it cannot be whitened and does not update.
    """
    channel = _fitted()

    output = channel.score(_frame(temperature=[20.0] * 30, climatology_z=[2.0] * 30))

    cusum = output.evidence["temperature_cusum"].to_list()
    assert cusum[0] == 0.0
    assert cusum[1] == pytest.approx(1.5, rel=CHART)
    assert cusum[2] == pytest.approx(3.0, rel=CHART)
    assert cusum[29] == pytest.approx(43.5, rel=CHART)
    assert output.score[29] > 0.5


def test_cusum_is_two_sided() -> None:
    """A step down is as much a step as a step up: `0, 1.5, 3.0` again."""
    channel = _fitted()

    output = channel.score(_frame(temperature=[20.0] * 3, climatology_z=[0.0, -2.0, -2.0]))

    cusum = output.evidence["temperature_cusum"].to_list()
    assert cusum[0] == 0.0
    assert cusum[1] == pytest.approx(1.5, rel=CHART)
    assert cusum[2] == pytest.approx(3.0, rel=CHART)


def test_a_missing_z_neither_updates_nor_resets_the_chart() -> None:
    """A level shift is still in progress while the sensor is silent.

    Restarting at every gap would make a drift with gaps invisible. A row whose z
    or whose predecessor's z is missing cannot be whitened, so it carries the
    statistic unchanged: `0, 1.5, 3.0, 3.0 (gap), 3.0 (no predecessor), 4.5`.
    """
    channel = _fitted()

    output = channel.score(
        _frame(temperature=[20.0] * 6, climatology_z=[0.0, 2.0, 2.0, None, 2.0, 2.0])
    )

    cusum = output.evidence["temperature_cusum"].to_list()
    assert cusum[3] == pytest.approx(3.0, rel=CHART)
    assert cusum[4] == pytest.approx(3.0, rel=CHART)
    assert cusum[5] == pytest.approx(4.5, rel=CHART)


def test_cusum_is_unmoved_by_a_single_spike() -> None:
    """The distinction that makes CUSUM worth having next to a z-score.

    One outlier is a spike -- Channel A's business. CUSUM's slack term absorbs it
    and the statistic stops climbing once the series returns, so Channel E does
    not simply duplicate the statistical channel on a different scale.
    """
    channel = _fitted()

    spiked = [0.0] * 5 + [30.0] + [0.0] * 6
    output = channel.score(_frame(temperature=[20.0] * 12, climatology_z=spiked))

    cusum = output.evidence["temperature_cusum"].to_list()
    # It rises once, at the spike, and then decays instead of accumulating.
    assert cusum[11] < cusum[5]


def test_a_variable_whose_clean_z_never_varied_has_a_silent_chart() -> None:
    """No innovation spread, no scale against which a shift could be called large.

    Silent (`None`), not infinite: dividing by a zero sigma would make every later
    wobble an unbounded shift and swamp the fusion.
    """
    flat = _clean().with_columns(pl.lit(0.0).alias("temperature_climatology_z"))
    channel = PersistenceChannel()
    channel.fit(flat)

    output = channel.score(_frame(temperature=[20.0] * 5, climatology_z=[3.0] * 5))

    assert output.evidence["temperature_cusum"].null_count() == 5


def test_the_chart_does_not_track_the_season() -> None:
    """The defect the phase-end review found, pinned exactly.

    The previous chart standardised every value against the whole clean record's
    mean and standard deviation, so months spent on one side of a four-year mean
    accumulated without bound and the chart followed the season instead of
    faults. The climatology z is relative to this station's own hour-of-day, month
    expectation, so adding a **different constant to every month** leaves every z
    -- and therefore the chart -- unchanged, to rounding. Break caught: any
    whole-record reference, or any input not relative to the station's climatology.
    """
    observations = generate_series("AWS-001", days=120, seed=11)
    offsets = {1: 0.0, 2: 12.0, 3: -9.0, 4: 20.0}
    seasonal = observations.with_columns(
        (
            pl.col("temperature")
            + pl.col("time").dt.month().replace_strict(offsets, return_dtype=pl.Float64)
        ).alias("temperature")
    )

    plain_features = build_features(observations)
    seasonal_features = build_features(seasonal)
    channel = PersistenceChannel()
    channel.fit(plain_features)

    plain = channel.score(plain_features).evidence["temperature_cusum"].to_numpy()
    shifted = channel.score(seasonal_features).evidence["temperature_cusum"].to_numpy()

    np.testing.assert_allclose(shifted, plain, rtol=0.0, atol=1e-6)
    # Vacuity guard: the raw temperatures really did move by the offsets.
    assert seasonal["temperature"].max() > observations["temperature"].max() + 10.0


def test_on_a_clean_record_the_chart_sits_near_zero() -> None:
    """In control, a CUSUM of white unit-variance input spends most of its time at or
    near zero: each step adds `u - k` with `k = 0.5`, negative more often than not,
    and the floor at zero forgets. The generator's temperature carries AR(1)
    synoptic noise, so its climatology z is strongly autocorrelated -- exactly what
    whitening exists for. Without it the chart accumulates every multi-day anomaly
    and the median runs far above `h`; with it the median sits well under one and
    excursions past `h` are rare.
    """
    features = build_features(generate_series("AWS-001", days=120, seed=11))
    channel = PersistenceChannel()
    channel.fit(features)

    cusum = channel.score(features).evidence["temperature_cusum"].drop_nulls().to_numpy()

    assert cusum.size > 0
    assert float(np.median(cusum)) < 1.0
    assert float(np.mean(cusum > CUSUM_DECISION_INTERVAL)) < 0.1


# ---------------------------------------------------------------------------
# the ambiguity Channel E must NOT resolve (§10.5)
# ---------------------------------------------------------------------------


def test_it_never_conditions_one_variables_evidence_on_another() -> None:
    """§10.5's deliberate ambiguity, held open on purpose.

    The same sustained temperature shift, twice. In the first frame pressure and
    humidity move with it, as they would in a real air-mass change; in the second
    they hold still, which is a calibration-offset signature. **Channel D
    separates those two cases. Channel E must not**, because deciding what
    persistence *means* is the extreme-event guard's job (§11.2), and a channel
    that pre-empted the guard would consume the evidence the guard needs.

    The assertion is on **temperature's evidence**, not on the combined score,
    and the distinction is the point. Pressure moved between the two frames, so
    pressure's *own* persistence evidence legitimately differs and the combined
    score may differ with it -- that is Channel E scoring each variable on its
    own behaviour, which is exactly right. What must not change is temperature's
    evidence, because that would mean the channel had consulted context it is not
    entitled to read.

    An earlier version asserted the combined scores were equal. It passed, but
    only because the clean fixture held pressure constant, giving it a zero
    standard deviation that silenced its CUSUM view whatever the frame said --
    so the assertion was carried by a degenerate reference rather than by the
    property it claimed. The fixture now gives every variable a live reference.
    """
    channel = _fitted()
    rows = 30
    shifted = [2.0] * rows

    coherent = _frame(
        temperature=[22.0] * rows,
        climatology_z=shifted,
        pressure_z=[4.0] * rows,
        humidity_z=[6.0] * rows,
    )
    incoherent = _frame(temperature=[22.0] * rows, climatology_z=shifted)

    from_coherent = channel.score(coherent).evidence
    from_incoherent = channel.score(incoherent).evidence

    temperature_terms = [name for name in from_coherent if name.startswith("temperature_")]
    assert temperature_terms, "the temperature evidence terms must exist to be compared"
    for term in temperature_terms:
        assert from_coherent[term].to_list() == from_incoherent[term].to_list(), term

    # And the fixture must actually have exercised the other variables, or the
    # comparison above would be vacuous.
    assert from_coherent["pressure_cusum"].to_list() != from_incoherent["pressure_cusum"].to_list()


# ---------------------------------------------------------------------------
# the constants, the edges, and the library
# ---------------------------------------------------------------------------


def test_each_floor_is_the_first_value_at_which_its_statistic_is_evidence() -> None:
    """Derived from the definitions, not chosen.

    One repetition is the first repeat there can be; one missing hour is the
    first absence there can be. The CUSUM decision interval is the published
    five-sigma convention, and the slack is the standard half-sigma that tunes
    the chart to a one-sigma shift.
    """
    assert IDENTICAL_REPETITION_FLOOR == 1.0
    assert MISSING_RUN_FLOOR == 1.0
    assert CUSUM_DECISION_INTERVAL == 5.0
    assert CUSUM_SLACK == 0.5
    # The collapse reference is the mirror of the scale percentile used
    # everywhere else, so the two tails are the same size by construction.
    assert pytest.approx(0.001) == COLLAPSE_PERCENTILE


def test_the_same_frame_scores_identically_twice() -> None:
    """PROP-05: a fitted channel is deterministic."""
    probe = _frame(temperature=[21.0] * 5, identical_run=[1, 2, 3, 4, 5])

    first = PersistenceChannel()
    first.fit(_clean())
    second = PersistenceChannel()
    second.fit(_clean())

    assert first.score(probe).score.to_list() == second.score(probe).score.to_list()


def test_a_second_fit_replaces_the_first_rather_than_accumulating() -> None:
    """Refitting is how one channel object moves between stations."""
    channel = _fitted()
    first_mean = channel.reference["temperature"].z_mean

    warmer = _clean().with_columns(pl.col("temperature_climatology_z") + 1.0)
    channel.fit(warmer)

    assert channel.reference["temperature"].z_mean == pytest.approx(first_mean + 1.0)


def test_it_reads_the_columns_the_feature_library_actually_emits() -> None:
    """The one test standing between this file and a library rename.

    It also pins behaviour the hand-built frames cannot: that a real freeze,
    produced by `build_features` rather than by hand, scores above the ordinary
    clean rows around it.
    """
    rows = 300
    temperature = [20.0 + 5.0 * ((index % 24) / 24.0) for index in range(rows)]
    for index in range(100, 112):  # a twelve-hour freeze
        temperature[index] = temperature[99]
    observations = pl.DataFrame(
        {
            "station_id": ["AWS-001"] * rows,
            "time": [START + dt.timedelta(hours=index) for index in range(rows)],
            "temperature": temperature,
            "pressure": [1000.0 + (index % 7) * 0.3 for index in range(rows)],
            "humidity": [55.0 + (index % 13) * 0.7 for index in range(rows)],
        }
    )
    built = build_features(observations)

    channel = PersistenceChannel()
    channel.fit(built)
    output = channel.score(built)

    assert output.score.len() == rows
    frozen_tail = output.score[111]
    ordinary = output.score[200]
    assert frozen_tail is not None
    assert ordinary is not None
    assert frozen_tail > ordinary
