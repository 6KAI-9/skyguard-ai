"""Tests for the model registry — the fitted artefacts the service scores with (P7).

Everything the engine does at inference time depends on state that was *fitted*
somewhere else: Channel A's fence and three normalising scales, Channel D's
robust covariance, Channel B's forest, Channel C's cross-fitted boosters. The
benchmarks fit that state fresh in-process on every run, which is right for a
benchmark and wrong for a service — a container that refits nine stations on
every start is a container that cannot answer a liveness probe.

So the registry exists to move the fit off the request path: fit once, write a
bundle, load it. That introduces exactly one new way for this system to be
wrong, and it is the reason this file's first test is the one it is.

**A bundle is only worth having if it round-trips exactly.** A channel whose
fitted state does not survive being written and read back does not announce
itself: it still scores, still returns numbers in `[0, 1]`, still passes every
boundedness check in `ChannelOutput`. It is simply a *different detector* from
the one that was measured, and every number in `benchmarks/results/` would
silently stop describing the thing actually running. Equality against the
in-memory channel is therefore asserted exactly, not approximately — a
tolerance here would be a tolerance on "is this the model we benchmarked?"

The clean frame comes from `generate_series` rather than being hand-built, for
the reason ADR-0017 §4 recorded the hard way: a fixture built from exactly
periodic sinusoids is annihilated by the robust estimators, fits a scale of
about `1e-13`, and then every assertion about scoring is an assertion about
floating-point dust. The generator's series is aperiodic and seeded, so it is
both realistic and reproducible.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from app.engine.channels.base import Channel
from app.engine.channels.coherence import CoherenceChannel
from app.engine.channels.isolation import IsolationChannel
from app.engine.channels.persistence import PersistenceChannel
from app.engine.channels.statistical import StatisticalChannel
from app.engine.channels.temporal import TemporalChannel
from app.engine.features import build_features
from app.engine.simulator.generator import generate_series
from app.services.registry import (
    ModelBundle,
    StaleBundleError,
    load_bundle,
    runtime_environment,
    save_bundle,
)

#: Fixed so the frame is identical on every machine and every run.
SEED = 7
STATION = "AWS-001"

#: Long enough that the 168-hour rolling windows and the climatology reference
#: are populated over most of the frame; short enough that fitting is quick.
DAYS = 45


@pytest.fixture(scope="module")
def clean_frame() -> pl.DataFrame:
    """One station's clean feature frame — what every channel's `fit` wants."""
    return build_features(generate_series(STATION, days=DAYS, seed=SEED))


def test_a_reloaded_bundle_scores_exactly_as_the_channel_it_was_built_from(
    tmp_path: Path, clean_frame: pl.DataFrame
) -> None:
    """Save, load, score — and get the same numbers the original channel gave.

    Fails if any part of a fitted channel is dropped, defaulted or re-derived on
    load, which is the failure mode that would otherwise reach production as a
    quietly different detector.
    """
    channel = StatisticalChannel()
    channel.fit(clean_frame)
    expected = channel.score(clean_frame).score.to_list()

    save_bundle(tmp_path, ModelBundle(version="test-bundle-1", stations={STATION: (channel,)}))
    reloaded = load_bundle(tmp_path)

    actual = reloaded.stations[STATION][0].score(clean_frame).score.to_list()

    assert actual == expected


#: Every channel the fusion consumes, each built the way the benchmarks build it
#: (`bench_channels.CHANNELS`) so that what round-trips here is what is measured
#: there. The stochastic ones are seeded for the same reason.
ALL_CHANNEL_FACTORIES = (
    ("statistical", lambda: StatisticalChannel()),
    ("coherence", lambda: CoherenceChannel(random_state=SEED)),
    ("persistence", lambda: PersistenceChannel()),
    ("isolation", lambda: IsolationChannel(random_state=SEED)),
    ("temporal", lambda: TemporalChannel(random_state=SEED)),
)


@pytest.mark.parametrize(
    ("name", "factory"),
    ALL_CHANNEL_FACTORIES,
    ids=[name for name, _ in ALL_CHANNEL_FACTORIES],
)
def test_every_channel_survives_the_round_trip_with_its_scores_intact(
    name: str, factory: object, tmp_path: Path, clean_frame: pl.DataFrame
) -> None:
    """The same exactness, channel by channel — because they do not serialise alike.

    Channel A and E hold plain floats and would round-trip under almost any
    encoding. B holds a scikit-learn forest, D a fitted robust covariance, C a
    set of LightGBM boosters, and those are the three that would break first and
    quietest under a hand-rolled one. Parametrising rather than asserting on a
    representative channel is deliberate: a representative channel here would be
    representative of the easy case.
    """
    channel: Channel = factory()  # type: ignore[operator]
    channel.fit(clean_frame)
    expected = channel.score(clean_frame).score.to_list()

    save_bundle(tmp_path, ModelBundle(version=f"test-{name}", stations={STATION: (channel,)}))
    reloaded = load_bundle(tmp_path)

    restored = reloaded.stations[STATION][0]
    assert restored.channel is channel.channel
    assert restored.score(clean_frame).score.to_list() == expected


def test_it_refuses_a_bundle_fitted_under_different_library_versions(
    tmp_path: Path, clean_frame: pl.DataFrame
) -> None:
    """A version skew must stop the load, not quietly change the detector.

    This is the bill for choosing pickle. A `ModelBundle` written under one
    scikit-learn and read under another either raises something unreadable deep
    inside the library, or — far worse — loads an object whose internals have
    been reinterpreted and scores differently from the thing the benchmarks
    measured. The second failure has no symptom: the numbers are still in
    `[0, 1]`, the API still answers, and every metric in `benchmarks/results/`
    has silently stopped describing what is running.

    So the bundle records the environment it was fitted in, and the loader
    compares before unpickling anything. The error names the library that moved,
    because "bundle is stale" without a name sends whoever reads it to the wrong
    place.
    """
    channel = StatisticalChannel()
    channel.fit(clean_frame)

    forged = dict(runtime_environment())
    forged["scikit-learn"] = "0.0.1-never-released"

    save_bundle(
        tmp_path,
        ModelBundle(version="skewed", stations={STATION: (channel,)}, environment=forged),
    )

    with pytest.raises(StaleBundleError, match="scikit-learn"):
        load_bundle(tmp_path)


def test_a_bundle_records_the_environment_it_was_fitted_in_by_default(
    tmp_path: Path, clean_frame: pl.DataFrame
) -> None:
    """The check above is worthless if recording the environment is opt-in.

    A caller that forgets `environment=` must still get a bundle that can be
    checked, so the default is the live one rather than an empty mapping — an
    empty mapping would compare equal to everything and disable the guard for
    exactly the callers most likely to need it.
    """
    channel = StatisticalChannel()
    channel.fit(clean_frame)

    save_bundle(tmp_path, ModelBundle(version="defaulted", stations={STATION: (channel,)}))

    assert load_bundle(tmp_path).environment == runtime_environment()
