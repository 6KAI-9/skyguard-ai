"""The inference service — the first time the engine is composed in the serving direction.

Every benchmark composes these parts to *measure* them. This composes them to
*answer*, and the two are not the same shape: a benchmark scores a whole suite
and reports aggregates, while the service takes one station's window and must
produce a per-row answer that the frozen contract will accept.

Three rules are pinned here, and all three are ones a working-looking service
can break silently.

**Root cause is attached only to flagged rows (ADR-0046 §4).** This is the one
that looks like a bug if you do not know why. Asked "given a fault, what kind?",
the tree answers on clean rows too — it names a fault type on a large majority of
them, because a clean row has no answer to give and the tree is not built to say
so. That is not a defect in a root-cause stage; it is a statement about where the
stage may run. ADR-0046 is explicit that P7's wiring must *enforce* the gate
rather than assume it.

**The order is fixed, and the threshold applies to the damped score at the
ungated operating point (ADR-0032).** The guard is a correction applied *at* an
operating point, not a different detector. A service that compared the damped
score against a threshold re-derived after damping would ship a guard that does
nothing while every log line said it was on.

**The narrative's assessment sentence stops refusing itself.** §11.3's paragraph
has ended with a refusal since P5 — "no root-cause classification is available" —
because §12 did not exist. It does now. The narrative itself needs no change; it
already accepts both fields (ADR-0036 decision 2), so this is caller-side wiring
and it is tested from the caller's side.

The bundle here is built in-test rather than loaded from `models/`, because a
trained bundle is a build artefact and is not in the repo. It is a *real* bundle
— really fitted channels, a really fitted guard, a really fitted fusion — just a
small and synthetic one.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import replace

import polars as pl
import pytest

from app.engine.calibration import IsotonicCalibrator
from app.engine.channels.coherence import CoherenceChannel
from app.engine.channels.isolation import IsolationChannel
from app.engine.channels.persistence import PersistenceChannel
from app.engine.channels.statistical import StatisticalChannel
from app.engine.channels.temporal import TemporalChannel
from app.engine.correction import MAX_INTERVAL_WIDTH, MAX_SPREAD
from app.engine.features import build_features
from app.engine.fusion import LearnedFusion
from app.engine.guard import ExtremeEventGuard
from app.engine.multivariate import fit_multivariate
from app.engine.simulator.generator import generate_series
from app.eval.baselines import select_threshold
from app.eval.harness import on_regular_hourly_grid
from app.schemas.common import QCFlag, RootCauseType
from app.schemas.inference import InferenceVerdict
from app.services.inference import detect, infer, infer_window
from app.services.inference.scoring import _diagnose
from app.services.ingest import CONTEXT_HOURS
from app.services.registry import ModelBundle

SEED = 7
STATION = "AWS-001"
DAYS = 60

#: The row every test probes. Far enough into the record that the 168-hour
#: rolling windows are populated, and held out of the training spikes below.
PROBE_ROW = 900

#: Rows the fixture injects spikes into to give the fusion something to learn
#: from — one a day, which puts the fixture's base rate in the same region as
#: FaultLab's suites (§9.2).
#:
#: The first attempt used six spikes in fourteen hundred rows. A logistic
#: regression fitted on that many positives is barely fitted at all: its
#: intercept dominates, its highest achievable score is a few per cent, and the
#: scores it gave to the six training spikes themselves spanned a factor of six.
#: Nothing could be concluded from such a model, so nothing could be tested
#: through it.
#:
#: `PROBE_ROW` is excluded along with its immediate neighbours, because every
#: rolling feature reads them: a model fitted on the row it is then asked about,
#: or on the rows either side of it, is answering from memory.
TRAINING_SPIKES = tuple(row for row in range(96, 1400, 24) if abs(row - PROBE_ROW) > 3)

#: Scales in the shape `classify` and `attribute` expect. Synthetic, because the
#: station is synthetic; the runner derives the real ones from the clean record
#: and checks them against the seal.
SCALES = {
    "temperature": 0.6,
    "pressure": 0.3,
    "humidity": 3.0,
    "vapour_pressure": 0.9,
}


@pytest.fixture(scope="module")
def clean() -> pl.DataFrame:
    """The station's clean record — what everything in the bundle is fitted on."""
    return generate_series(STATION, days=DAYS, seed=SEED)


@pytest.fixture(scope="module")
def bundle(clean: pl.DataFrame) -> ModelBundle:
    """A small but genuinely fitted bundle for one synthetic station.

    The fusion needs labels, which a clean record does not have, so it is fitted
    the way the real runner fits it: spikes are injected at known rows, the
    fitted channels score that frame, and those rows are the positives. The
    operating point is then *selected* on the same frame, never assumed.

    Two earlier versions of this fixture were wrong in instructive ways, and
    `TRAINING_SPIKES` records the second. The first fitted the fusion on
    hand-invented channel scores — every column identical — which produced a
    model demanding that all five channels fire at once. That is an artefact of
    the fixture, not a property of this detector, and a fixture whose model is
    wrong in ways the real one is not tests only itself.

    `PROBE_ROW` and its neighbours are held out of the training spikes, so
    nothing the tests ask about was fitted on.
    """
    features = build_features(clean)

    fitted: list[object] = []
    for channel in (
        StatisticalChannel(),
        CoherenceChannel(random_state=SEED),
        PersistenceChannel(),
        IsolationChannel(random_state=SEED),
        TemporalChannel(random_state=SEED),
    ):
        channel.fit(features)
        fitted.append(channel)

    guard = ExtremeEventGuard()
    guard.fit(features)

    training = clean
    for row in TRAINING_SPIKES:
        training = _with_spike(training, at=row, delta=16.0)
    training_features = build_features(training)

    scores = {
        channel.channel: channel.score(training_features).score  # type: ignore[attr-defined]
        for channel in fitted
    }
    truth = pl.Series(
        "truth",
        [index in set(TRAINING_SPIKES) for index in range(training_features.height)],
    )

    # Fused over the channels this bundle fitted: a five-channel bundle is a valid one
    # (Channel F unenabled, ADR-0088 §4), and serving must honour whichever it holds.
    fusion = LearnedFusion(channels=tuple(c.channel for c in fitted))  # type: ignore[attr-defined]
    fusion.fit(scores, truth)

    # The operating point is *selected*, exactly as the real runner selects it,
    # and never assumed. A round number like 0.5 is meaningless here: fitted on
    # a base rate of a few faulted rows in fourteen hundred, this fusion's
    # intercept is strongly negative and its highest achievable score is a small
    # fraction of one. A fixture that hardcoded 0.5 would flag nothing, and the
    # tests would then be measuring an arbitrary constant rather than the
    # detector.
    fused = fusion.score(scores)
    threshold = select_threshold(fused, truth)

    # Fitted in-sample here, which the shipping runner must not do — ADR-0034
    # requires the cross-fitted calibrator, and `test_training_runner.py` is
    # where that rule is pinned. This fixture needs *a* calibrator so the
    # payload's probability field is populated at all; which one it is is not
    # this file's subject.
    calibrator = IsotonicCalibrator()
    calibrator.fit(fused, truth)

    return ModelBundle(
        version="test-inference-bundle",
        stations={STATION: tuple(fitted)},  # type: ignore[arg-type]
        guards={STATION: guard},
        scales={STATION: SCALES},
        fusion=fusion,
        calibrator=calibrator,
        threshold=threshold,
        guard_lambda=0.35,
        histories={STATION: clean},
    )


def _with_spike(clean: pl.DataFrame, *, at: int, delta: float) -> pl.DataFrame:
    """The clean record with one temperature reading displaced — an obvious fault."""
    values = clean["temperature"].to_list()
    values[at] = values[at] + delta
    return clean.with_columns(pl.Series("temperature", values, dtype=pl.Float64))


def test_root_cause_is_attached_only_to_flagged_rows(
    bundle: ModelBundle, clean: pl.DataFrame
) -> None:
    """ADR-0046 §4's gate, enforced by the wiring rather than assumed.

    The tree names a fault type on most clean rows, so running it ungated would
    decorate a calm network with confident diagnoses of faults that are not
    there. Every unflagged row must therefore carry no root cause at all — not a
    low-confidence one, not `UNKNOWN` with a number attached.
    """
    detections = detect(
        _with_spike(clean, at=PROBE_ROW, delta=18.0), station_id=STATION, bundle=bundle
    )

    unflagged = [d for d in detections if not d.flagged]
    assert unflagged, "the fixture must contain clean rows or this proves nothing"
    assert all(d.root_cause is None for d in unflagged)
    assert all(d.faulty_variable is None for d in unflagged)

    flagged = [d for d in detections if d.flagged]
    assert flagged, "the injected spike must be flagged or the gate is untested"
    assert all(d.root_cause is not None for d in flagged)


def test_an_obvious_temperature_spike_is_flagged_and_attributed_to_temperature(
    bundle: ModelBundle, clean: pl.DataFrame
) -> None:
    """The end-to-end path: a displaced reading comes back named and blamed.

    §10.4's own argument is what makes this answerable — temperature moved and
    humidity did not, which would require the air's water vapour to have changed
    by an impossible amount in one hour, so the sensor is the suspect and not the
    weather.
    """
    detections = detect(
        _with_spike(clean, at=PROBE_ROW, delta=18.0), station_id=STATION, bundle=bundle
    )

    spiked = detections[PROBE_ROW]
    assert spiked.flagged
    assert spiked.faulty_variable == "temperature"
    assert spiked.root_cause is RootCauseType.SPIKE


def test_the_threshold_is_applied_to_the_damped_score(
    bundle: ModelBundle, clean: pl.DataFrame
) -> None:
    """ADR-0032: the guard damps, and the flag is read off the damped score.

    Both scores are returned so the two can never be confused by a caller, and
    so this can assert the relationship rather than trust it: damping only ever
    reduces, and the flag must follow the damped number.
    """
    detections = detect(
        _with_spike(clean, at=PROBE_ROW, delta=18.0), station_id=STATION, bundle=bundle
    )
    scored = [d for d in detections if d.score is not None and d.ungated_score is not None]
    assert scored
    assert bundle.threshold is not None

    assert all(d.score <= d.ungated_score + 1e-12 for d in scored)
    assert all(d.flagged == (d.score >= bundle.threshold) for d in scored)


def test_the_narrative_stops_refusing_its_assessment_on_a_flagged_row(
    bundle: ModelBundle, clean: pl.DataFrame
) -> None:
    """§11.3's paragraph has refused this sentence since P5 for want of a root cause.

    The refusal was correct while §12 did not exist. With the tree wired in it is
    merely stale on any row the tree can classify, and the fix is caller-side:
    the narrative already accepts both fields.
    """
    detections = detect(
        _with_spike(clean, at=PROBE_ROW, delta=18.0), station_id=STATION, bundle=bundle
    )
    spiked = detections[PROBE_ROW]

    assert spiked.narrative
    assert "no root-cause classification is available" not in spiked.narrative


def test_every_row_is_answered_in_order_with_timezone_aware_timestamps(
    bundle: ModelBundle, clean: pl.DataFrame
) -> None:
    """One answer per row, same order, no naive datetimes (§6.5).

    Order matters because the caller joins these back onto the observations it
    submitted; a reordered result would attach every verdict to the wrong
    reading without any of them looking wrong.
    """
    detections = detect(clean, station_id=STATION, bundle=bundle)

    assert len(detections) == clean.height
    assert [d.timestamp for d in detections] == clean["time"].to_list()
    assert all(d.timestamp.tzinfo is not None for d in detections)
    assert all(d.timestamp.utcoffset() == dt.timedelta(0) for d in detections)


def test_a_station_the_bundle_does_not_know_is_refused(
    bundle: ModelBundle, clean: pl.DataFrame
) -> None:
    """Better a loud refusal than a verdict from another station's reference.

    Every channel's normalisation is fitted per station (§10.5). Scoring
    AWS-002's readings against AWS-001's fence would produce numbers that look
    entirely ordinary and mean nothing.
    """
    with pytest.raises(KeyError, match="AWS-999"):
        detect(clean, station_id="AWS-999", bundle=bundle)


def test_a_bundle_without_a_fusion_cannot_detect(bundle: ModelBundle, clean: pl.DataFrame) -> None:
    """A channels-only bundle is legal to build and must not silently half-work.

    This is exactly what `train_bundle.py` writes when `--scenarios` is omitted:
    real fitted channels, no supervised layer. It has to fail loudly rather than
    produce scores nothing can threshold.
    """
    channels_only = ModelBundle(
        version="channels-only",
        stations=bundle.stations,
        guards=bundle.guards,
        scales=bundle.scales,
    )

    with pytest.raises(ValueError, match="fusion"):
        detect(clean, station_id=STATION, bundle=channels_only)


#: A row late in January, so the full record holds 29 earlier readings in its
#: (month, hour) cell while a 169-hour window alone holds seven -- below
#: `MINIMUM_CLIMATOLOGY_SAMPLES`, which is the live failure (BLOCKERS 2026-09-24).
LIVE_ROW = 700


def test_a_live_window_scores_as_the_full_record_when_the_bundle_carries_history(
    bundle: ModelBundle, clean: pl.DataFrame
) -> None:
    """Ingest scores a 169-hour window; the benchmark scored the whole record.

    They are the same detector only if the window's climatology reference is
    seeded from the record before it. Without that seed every climatology z in
    the window was null, and a gross calibration offset scored under a tenth of
    what the benchmark scored it.
    """
    faulted = _with_spike(clean, at=LIVE_ROW, delta=18.0)
    whole = detect(faulted, station_id=STATION, bundle=bundle)

    for row in range(LIVE_ROW, LIVE_ROW + 3):
        window = faulted.slice(row - CONTEXT_HOURS, CONTEXT_HOURS + 1)
        live = detect(window, station_id=STATION, bundle=bundle)[-1]

        assert live.timestamp == whole[row].timestamp
        for channel, expected in whole[row].evidence.items():
            actual = live.evidence[channel]
            assert (actual is None) == (expected is None), (row, channel)
            if expected is not None and actual is not None:
                assert actual == pytest.approx(expected, rel=1e-6, abs=1e-9), (row, channel)
        assert live.score == pytest.approx(whole[row].score, rel=1e-6, abs=1e-9)


def test_a_frozen_hygrometer_is_attributed_to_humidity(
    bundle: ModelBundle, clean: pl.DataFrame
) -> None:
    """The live FaultLab run named temperature for a frozen humidity sensor
    (BLOCKERS 2026-09-24 finding 3). The tree's FROZEN has to reach attribution.
    """
    stuck_from, stuck_to = LIVE_ROW, LIVE_ROW + 48
    humidity = clean["humidity"].to_list()
    held = humidity[stuck_from]
    humidity[stuck_from:stuck_to] = [held] * (stuck_to - stuck_from)
    frozen = clean.with_columns(pl.Series("humidity", humidity, dtype=pl.Float64))

    # The fixture's fusion learned spikes only, so it would not flag a freeze and
    # `detect` would never reach attribution. `_diagnose` is the wiring under
    # test -- tree into attribution -- so it is driven with every row flagged.
    features = build_features(frozen.slice(0, stuck_to), history=clean)
    evidence = {c.channel: c.score(features).score for c in bundle.stations[STATION]}
    causes, blamed, _ = _diagnose(
        features, bundle.scales[STATION], evidence, [True] * features.height
    )

    diagnosed = [
        blamed[index]
        for index in range(stuck_from, stuck_to)
        if causes[index] is RootCauseType.FROZEN
    ]
    assert diagnosed, "the tree must call the freeze FROZEN or this proves nothing"
    assert set(diagnosed) == {"humidity"}


def test_a_bundle_without_the_stations_history_cannot_detect(
    bundle: ModelBundle, clean: pl.DataFrame
) -> None:
    """Scored without history, a live window's climatology is silently null and
    every verdict reads calmer than the measured detector would. That half-works,
    so it is refused, as a bundle without a fusion is.
    """
    with pytest.raises(ValueError, match="history"):
        detect(clean, station_id=STATION, bundle=replace(bundle, histories={}))


# ---------------------------------------------------------------------------
# the frozen verdict (P7.2b)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def correcting(bundle: ModelBundle, clean: pl.DataFrame) -> ModelBundle:
    """The same bundle, plus the fitted state §13's corrector needs.

    The regression is fitted on the clean record, as `bench_correction` fits it.
    The ensemble's weights, interval and gate thresholds are *inputs* here rather
    than derived — ADR-0042 decision 3 is explicit that `correct` never fits
    them, and deriving them properly needs the masked-probe protocol on `val`
    that the training runner runs. What this fixture exercises is the wiring.
    """
    frame = on_regular_hourly_grid(clean)
    models = {
        variable: fit_multivariate(frame, variable)
        for variable in ("temperature", "pressure", "humidity")
    }

    return replace(
        bundle,
        multivariate={STATION: models},
        correction={
            variable: {
                "weights": {"temporal": 0.5, "local": 0.3, "multivariate": 0.2},
                "residual_quantiles": [-1.0, 1.0],
                "tau_spread": MAX_SPREAD[variable],
                "tau_width": MAX_INTERVAL_WIDTH[variable],
            }
            for variable in ("temperature", "pressure", "humidity")
        },
    )


def test_every_row_becomes_a_verdict_the_frozen_contract_accepts(
    correcting: ModelBundle, clean: pl.DataFrame
) -> None:
    """Construction *is* the assertion: `InferenceVerdict` validates itself.

    The contract enforces three things the engine could get wrong and no other
    test here would notice — contributions summing to one, severity agreeing
    with its own score's §11.1 band, and a timezone-aware timestamp. Pydantic
    raises on all three, so a run that produces a verdict per row has already
    proved them.
    """
    verdicts = infer(
        _with_spike(clean, at=PROBE_ROW, delta=18.0), station_id=STATION, bundle=correcting
    )

    assert len(verdicts) == clean.height
    assert all(isinstance(v, InferenceVerdict) for v in verdicts)
    assert [v.timestamp for v in verdicts] == clean["time"].to_list()
    assert all(v.station_id == STATION for v in verdicts)


def test_a_correction_never_mutates_the_raw_observation(
    correcting: ModelBundle, clean: pl.DataFrame
) -> None:
    """ADR-0005's rule, visible in the payload itself.

    `observed` must still carry exactly what the station sent, even on the row
    the corrector disagreed with most. A payload where the corrected value had
    quietly replaced the reading would make "can we trust your correction?"
    unanswerable by inspection, which is the whole reason the raw row is
    immutable.
    """
    spiked = _with_spike(clean, at=PROBE_ROW, delta=18.0)
    submitted = spiked["temperature"][PROBE_ROW]

    verdicts = infer(spiked, station_id=STATION, bundle=correcting)
    row = verdicts[PROBE_ROW]

    assert row.observed.temperature == submitted
    if row.correction.applied:
        assert row.correction.value != submitted


def test_an_unflagged_row_publishes_no_diagnosis(
    correcting: ModelBundle, clean: pl.DataFrame
) -> None:
    """The frozen contract requires a `root_cause`, so the gate must speak in its vocabulary.

    `InferenceVerdict.root_cause` is not optional, so ADR-0046 §4's gate cannot
    be expressed by omitting the field. It is expressed by asserting nothing:
    `UNKNOWN`, no faulty variable, and zero confidence. The classifier still
    never runs on these rows, so no diagnosis is invented — the payload simply
    says it has none.
    """
    verdicts = infer(
        _with_spike(clean, at=PROBE_ROW, delta=18.0), station_id=STATION, bundle=correcting
    )
    detections = detect(
        _with_spike(clean, at=PROBE_ROW, delta=18.0), station_id=STATION, bundle=correcting
    )

    unflagged = [v for v, d in zip(verdicts, detections, strict=True) if not d.flagged]
    assert unflagged

    assert all(v.root_cause.type is RootCauseType.UNKNOWN for v in unflagged)
    assert all(v.root_cause.faulty_variable is None for v in unflagged)
    assert all(v.root_cause.confidence == 0.0 for v in unflagged)


def test_detection_confidence_is_not_a_second_copy_of_the_probability(
    correcting: ModelBundle, clean: pl.DataFrame
) -> None:
    """§11.1 keeps three numbers separate; always-equal is how they get merged.

    §15.1's worked example happens to show `detection_confidence` and
    `calibrated_probability` with the same value, and the Day-2 mock copied that.
    Reading it as a rule would mean shipping two names for one number, which is
    exactly the conflation §11.1 forbids and the schema's own docstring warns
    about. Here it answers a different question — how much of the evidence was
    actually available on this row — so the two must be free to disagree.
    """
    verdicts = infer(
        _with_spike(clean, at=PROBE_ROW, delta=18.0), station_id=STATION, bundle=correcting
    )

    pairs = [
        (v.anomaly.detection_confidence, v.anomaly.calibrated_probability)
        for v in verdicts
        if v.anomaly.calibrated_probability is not None
    ]
    assert pairs, "nothing was calibrated, so this proves nothing"
    assert any(confidence != probability for confidence, probability in pairs)


def test_trust_is_reported_for_both_scopes_and_stays_on_its_scale(
    correcting: ModelBundle, clean: pl.DataFrame
) -> None:
    """§12.4's two scopes, and §20.1's insistence that neither is a scientific standard."""
    verdicts = infer(
        _with_spike(clean, at=PROBE_ROW, delta=18.0), station_id=STATION, bundle=correcting
    )

    assert all(0 <= v.trust_score.observation <= 100 for v in verdicts)
    assert all(0 <= v.trust_score.station <= 100 for v in verdicts)


def test_a_healthy_reading_is_not_offered_a_replacement(
    correcting: ModelBundle, clean: pl.DataFrame
) -> None:
    """§13 corrects what is wrong. It does not second-guess a good reading.

    `bench_correction` masks the **labelled** cells and scores the corrector on
    those; it never asks for an estimate of a reading that arrived intact. The
    serving analogue has to be the same, and getting it wrong is not subtle: the
    first run of this against a real station proposed a replacement for 1976 of
    2000 clean rows. Every one of those would have reached §13.3's audit trail as
    a correction of a reading that needed none, and the dashboard would have
    shown a healthy station disagreeing with itself almost everywhere.

    A cell is corrected when the row says something is wrong with *that*
    variable: the reading is missing, Layer-0 flagged it, or the detector flagged
    the row and §12.2 blamed that variable — which is exactly what a FaultLab
    label's `variable` field supplies in the benchmark.
    """
    verdicts = infer(clean, station_id=STATION, bundle=correcting)
    detections = detect(clean, station_id=STATION, bundle=correcting)

    healthy = [
        verdict
        for verdict, row in zip(verdicts, detections, strict=True)
        if not row.flagged
        and all(value is not None for value in row.observed.values())
        and row.qc.temperature is QCFlag.GOOD
        and row.qc.pressure is QCFlag.GOOD
        and row.qc.humidity is QCFlag.GOOD
    ]
    assert healthy, "the clean record must contain healthy rows or this proves nothing"

    assert not any(verdict.correction.applied for verdict in healthy)


def test_a_missing_reading_is_a_hole_the_corrector_may_fill(
    correcting: ModelBundle, clean: pl.DataFrame
) -> None:
    """The counterpart: a cell that is genuinely absent is what §13 exists for.

    Without this the previous test would be satisfied by a corrector that never
    proposes anything at all, which would be a different bug wearing the same
    green tick.
    """
    values = clean["temperature"].to_list()
    hole = PROBE_ROW
    values[hole] = None
    holed = clean.with_columns(pl.Series("temperature", values, dtype=pl.Float64))

    verdicts = infer(holed, station_id=STATION, bundle=correcting)
    row = verdicts[hole]

    assert row.observed.temperature is None
    assert row.correction.applied, "a missing reading is precisely the hole §13 fills"
    assert row.correction.value is not None


def test_a_bundle_without_correction_state_cannot_produce_a_verdict(
    bundle: ModelBundle, clean: pl.DataFrame
) -> None:
    """No placeholder verdicts: a bundle that cannot correct must not pretend to.

    The frozen `Correction` has no field separating "the gate refused" from "no
    corrector exists", so emitting `applied=False` here would publish a missing
    feature as a considered refusal (ADR-0051 §4). Refusing is the honest
    behaviour, and `detect` remains available for the detection half alone.
    """
    with pytest.raises(ValueError, match="correct"):
        infer(clean, station_id=STATION, bundle=bundle)


# ---------------------------------------------------------------------------
# §12.3's health, kept rather than discarded (P7.4c-2)
# ---------------------------------------------------------------------------


def test_the_window_answer_carries_the_same_verdicts_infer_returns(
    correcting: ModelBundle, clean: pl.DataFrame
) -> None:
    """`infer` is the window answer minus its health; nothing else may differ."""
    window = infer_window(clean, station_id=STATION, bundle=correcting)

    assert window.verdicts == infer(clean, station_id=STATION, bundle=correcting)


def test_the_window_answer_reports_health_for_every_measured_variable(
    correcting: ModelBundle, clean: pl.DataFrame
) -> None:
    """The whole report, not the number: every field `sensor_health` stores."""
    window = infer_window(clean, station_id=STATION, bundle=correcting)

    assert set(window.health) == {"temperature", "pressure", "humidity"}
    for report in window.health.values():
        assert 0.0 <= report.health <= 100.0
        assert set(report.penalties) == {"anomaly", "drift", "missing", "instability"}


def test_a_variable_that_stops_reporting_shows_it_in_its_own_report_only(
    correcting: ModelBundle, clean: pl.DataFrame
) -> None:
    """§12.3 is per variable: a silent hygrometer must not mark down the thermometer.

    This is what makes the reports *this window's*: a mapping that returned the
    same report for every variable, or one computed from somewhere else, would
    pass the shape test above and fail this one.
    """
    values = clean["humidity"].to_list()
    tail = clean.height - 48
    silent = clean.with_columns(
        pl.Series("humidity", values[:tail] + [None] * 48, dtype=pl.Float64)
    )

    health = infer_window(silent, station_id=STATION, bundle=correcting).health

    assert health["humidity"].penalties["missing"] > 0.5
    assert health["temperature"].penalties["missing"] == 0.0
    assert health["humidity"].health < health["temperature"].health
