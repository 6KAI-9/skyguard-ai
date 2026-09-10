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
from app.schemas.common import EvidenceChannel

UTC = dt.UTC
START = dt.datetime(2024, 5, 1, tzinfo=UTC)

#: A benign rolling standard deviation for the variables a test is not exercising.
QUIET = 1.0

#: The clean means of the two variables that are usually not under test. The
#: helper below parks them at exactly these values, and `_clean` oscillates them
#: symmetrically about the same numbers, so their CUSUM view is *live* -- the
#: clean spread is non-zero -- yet silent on a frame that is not exercising them.
#: Parking them at a value the reference had never seen would let their own
#: evidence leak into every assertion about temperature.
PRESSURE_MEAN = 1000.0
HUMIDITY_MEAN = 55.0


def _frame(
    *,
    temperature: list[float | None],
    identical_run: list[int | None] | None = None,
    missing_run: list[int | None] | None = None,
    rollstd_3h: list[float | None] | None = None,
    rollstd_24h: list[float | None] | None = None,
    pressure: list[float | None] | None = None,
    humidity: list[float | None] | None = None,
) -> pl.DataFrame:
    """A frame carrying exactly the columns Channel E reads.

    Only `temperature` is under test unless `pressure`/`humidity` are given; both
    otherwise sit at their clean means, where they produce no evidence at all, so
    any score the channel returns is attributable to the temperature views. The
    column *names* are pinned separately against the real feature library.
    """
    rows = len(temperature)
    frame: dict[str, list[object]] = {
        "station_id": ["AWS-001"] * rows,
        "time": [START + dt.timedelta(hours=index) for index in range(rows)],
    }
    overrides: dict[str, pl.DataType] = {}

    for variable, values in (
        ("temperature", temperature),
        ("pressure", pressure if pressure is not None else [PRESSURE_MEAN] * rows),
        ("humidity", humidity if humidity is not None else [HUMIDITY_MEAN] * rows),
    ):
        under_test = variable == "temperature"
        frame[variable] = list(values)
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
    # Symmetric about their means over any whole number of periods, and 400 rows
    # is 50 periods of 8 and 40 of 10 -- so the fitted mean is the constant the
    # helper parks these at, while the fitted spread is genuinely non-zero.
    pressure = [PRESSURE_MEAN + 2.0 * ((index % 8) - 3.5) / 3.5 for index in range(rows)]
    humidity = [HUMIDITY_MEAN + 5.0 * ((index % 10) - 4.5) / 4.5 for index in range(rows)]
    return _frame(
        temperature=temperature,
        rollstd_3h=spread,
        rollstd_24h=spread,
        pressure=pressure,
        humidity=humidity,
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

    The value is pinned to the clean mean so the CUSUM view is silent and the
    score is attributable to the run-length view alone. Asserting `score == 0`
    against an arbitrary value tested the sum of four views while claiming to
    test one -- and it failed against correct code, because a value two sigma
    from the clean mean legitimately moves CUSUM.
    """
    channel = _fitted()
    at_rest = channel.reference["temperature"].mean

    output = channel.score(_frame(temperature=[at_rest], identical_run=[1]))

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
    information. The temperature is pinned to the clean mean for the same reason
    as above: to leave the collapse view as the only one that could speak.
    """
    channel = _fitted()
    at_rest = channel.reference["temperature"].mean

    output = channel.score(_frame(temperature=[at_rest], rollstd_3h=[QUIET * 0.6]))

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


def test_cusum_detects_a_sustained_level_shift() -> None:
    """A calibration offset is a small step that never comes back.

    No single observation is remarkable, which is why a threshold detector misses
    it; the cumulative sum is what makes a persistent small bias visible.
    """
    channel = _fitted()
    clean_mean = channel.reference["temperature"].mean

    shifted = [clean_mean + 2.0] * 30
    output = channel.score(_frame(temperature=shifted))

    assert output.evidence["temperature_cusum"][29] > output.evidence["temperature_cusum"][0]
    assert output.score[29] > 0.5


def test_cusum_is_unmoved_by_a_single_spike() -> None:
    """The distinction that makes CUSUM worth having next to a z-score.

    One outlier is a spike -- Channel A's business. CUSUM's slack term absorbs it
    and the statistic stops climbing once the series returns, so Channel E does
    not simply duplicate the statistical channel on a different scale.
    """
    channel = _fitted()
    clean_mean = channel.reference["temperature"].mean

    steady = [clean_mean] * 12
    spiked = [*steady[:5], clean_mean + 30.0, *steady[6:]]
    output = channel.score(_frame(temperature=spiked))

    cusum = output.evidence["temperature_cusum"].to_list()
    # It rises once, at the spike, and then decays instead of accumulating.
    assert cusum[11] < cusum[5]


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
    at_rest = channel.reference["temperature"].mean
    rows = 30
    shifted = [at_rest + 2.0] * rows

    coherent = _frame(
        temperature=shifted,
        pressure=[PRESSURE_MEAN + 4.0] * rows,
        humidity=[HUMIDITY_MEAN + 6.0] * rows,
    )
    incoherent = _frame(temperature=shifted)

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
    first_mean = channel.reference["temperature"].mean

    warmer = _clean().with_columns(pl.col("temperature") + 10.0)
    channel.fit(warmer)

    assert channel.reference["temperature"].mean == pytest.approx(first_mean + 10.0)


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
