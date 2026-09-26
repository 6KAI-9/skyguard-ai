"""The model registry — fitted engine state, written once and loaded by the service.

Every channel in `engine/channels/` separates `fit` from `score` (ADR-0020), and
the benchmarks exercise both on every run. A service cannot: fitting nine
stations' channels on each start would put a multi-minute job in front of the
readiness probe, and refitting per request would put it in front of every user.

So the fit moves out of the request path and into an artefact. This module is
that artefact's reader and writer, and nothing more — it does not decide *what*
to fit, which is the training runner's job, and it does not score, which is the
inference service's.

**Why pickle, and what that commits us to.** The fitted state is not uniformly
serialisable: Channel A's and E's references are plain floats, but Channel B
holds a scikit-learn `IsolationForest`, Channel D a fitted robust covariance and
Channel C a set of LightGBM boosters. Only their own libraries can write those
faithfully, and a hand-rolled JSON encoding per channel would be four more
things to keep in step with four upstream libraries. `pickle` is stdlib, so this
adds no dependency (ROADMAP §1.1), and the round-trip is asserted exactly rather
than assumed.

The cost is stated rather than discovered later: **a bundle is only loadable by
compatible library versions, and only trustworthy if we produced it.** Pickle
executes code on load, so a bundle is never fetched from anywhere — it is built
by our own training runner, on this machine, from data already in this repo.
Both of those become enforced checks in the manifest work that follows; today
they are the reason this module has no URL-shaped argument anywhere in it.
"""

from __future__ import annotations

import json
import pickle
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import polars as pl

from app.engine.calibration import IsotonicCalibrator
from app.engine.channels.base import Channel
from app.engine.fusion import LearnedFusion
from app.engine.guard import ExtremeEventGuard
from app.engine.multivariate import MultivariateModel

#: The fitted state itself. Named rather than inlined because the loader and the
#: writer must never disagree about it.
BUNDLE_FILE = "bundle.pickle"

#: The bundle's description of itself, in plain JSON. Deliberately *outside* the
#: pickle: its whole job is to be readable before anything is unpickled, and a
#: field inside the payload could only be read by first doing the thing it
#: exists to authorise.
MANIFEST_FILE = "manifest.json"

#: The libraries whose fitted objects end up inside the pickle. A change in any
#: of them can alter how that object is reconstructed, so each is recorded and
#: compared. Nothing else is: pinning libraries the bundle does not contain
#: would make the guard fire on upgrades that cannot affect it, and a guard that
#: cries wolf gets switched off.
PICKLED_LIBRARIES = ("scikit-learn", "lightgbm", "numpy", "polars")


class StaleBundleError(RuntimeError):
    """A bundle cannot be trusted in this process, and says which library moved."""


def runtime_environment() -> dict[str, str]:
    """The installed versions of every library a bundle's contents depend on.

    A library that is somehow absent is recorded as `"absent"` rather than
    omitted: a missing key and a missing library would otherwise be the same
    thing to the comparison, and the second is a much louder problem.
    """
    environment: dict[str, str] = {}
    for library in PICKLED_LIBRARIES:
        try:
            environment[library] = version(library)
        except PackageNotFoundError:
            environment[library] = "absent"
    return environment


#: Fields `ModelBundle` gained after bundles were already pickled and committed, and
#: the value an older bundle means by leaving them out. `references` (ADR-0088): no
#: ERA5 reference, so Channel F is silent -- which is what that bundle was measured as.
_ADDED_AFTER_PICKLING: dict[str, Any] = {"references": dict}


@dataclass(frozen=True)
class ModelBundle:
    """Fitted engine state for a whole network, as one loadable unit.

    `stations` maps a station id to the channels fitted **on that station's**
    clean data. Per-station is not an implementation detail to be tidied away
    later: §10.5 requires each channel's normalising reference to come from the
    station it scores, and a bundle that pooled them would be a different
    detector from the one the benchmarks measured.
    """

    version: str
    stations: dict[str, tuple[Channel, ...]] = field(default_factory=dict)

    #: The extreme-event guard, also fitted per station on the clean record.
    #: Separate from `stations` because it is not a channel: it does not score
    #: rows, it gates a score that fusion has already produced (§11.2).
    guards: dict[str, ExtremeEventGuard] = field(default_factory=dict)

    #: The supervised layer. Fitted on pooled, labelled `val` rows rather than on
    #: the clean record, because it needs labels and the clean record has none
    #: (ADR-0030). One fusion for the network, not one per station.
    fusion: LearnedFusion | None = None

    #: Cross-fitted on out-of-fold `val` scores, never in-sample (ADR-0034). The
    #: in-sample calibrator is `bench_calibration`'s control for measuring
    #: optimism; shipping it would mean shipping the control.
    calibrator: IsotonicCalibrator | None = None

    #: The operating point, chosen on `val` and never on `test` (§9.3, ADR-0018
    #: §1), and chosen on the **ungated** score. `guard_lambda` is then tuned at
    #: this fixed threshold: the guard is a correction applied *at* an operating
    #: point, not a different detector, so re-thresholding after damping lets the
    #: detector undo the guard and drives `lambda` to zero (ADR-0032).
    threshold: float | None = None
    guard_lambda: float | None = None

    #: `sigma_r` per variable per station, plus a commensurable one for vapour
    #: pressure. **An input to §12.1's tree and §12.2's attribution, never
    #: something they fit** (ADR-0039 decision 3, ADR-0040 decision 4): both
    #: divide by these and compare against shared cut points, so the four must
    #: come from one estimator or the cut points mean four different things.
    #: The three measured variables are frozen — the sealed suites are
    #: parameterised by them — and the training runner refuses to build a bundle
    #: whose recomputed values do not reproduce the seal.
    scales: dict[str, dict[str, float]] = field(default_factory=dict)

    #: §13.1's regression estimator, per station per variable, fitted on the
    #: clean record. This is ADR-0048 finding 3's *fitted* regression, not the
    #: sign-blind predecessor it replaced — humidity moves against temperature,
    #: and an estimator that assumed otherwise predicted the wrong direction.
    multivariate: dict[str, dict[str, MultivariateModel]] = field(default_factory=dict)

    #: §13.1's ensemble weights, §13.2's interval and the gate's per-variable
    #: thresholds, keyed by variable. **Derived on `val` and never fitted by the
    #: corrector** (ADR-0042 decision 3, ADR-0043 decision 7). Network-wide
    #: rather than per station, because that is the level `bench_correction`
    #: derives them at: the probes are pooled across stations.
    correction: dict[str, dict[str, Any]] = field(default_factory=dict)

    #: Each station's clean measured record -- `time`, `temperature`, `pressure`,
    #: `humidity` -- kept so a live window's climatology reference can be seeded
    #: from the rows before it (`build_features(history=...)`). The reference is
    #: expanding, and a 169-hour window alone leaves every climatology z null, so
    #: without this the service is a calmer detector than the one benchmarked
    #: (BLOCKERS 2026-09-24). Raw rows rather than precomputed totals, because
    #: the served record can overlap it -- the demo replays its last year -- and
    #: only rows strictly before each window may enter that window's reference.
    histories: dict[str, pl.DataFrame] = field(default_factory=dict)

    #: ADR-0088: ERA5 pressure per station (`time`, `era5_pressure_msl`), joined by time
    #: at scoring. Absent -> Channel F is silent for that station, never an error:
    #: operations run past the vendored period, and ERA5 publishes days late.
    references: dict[str, pl.DataFrame] = field(default_factory=dict)

    #: Defaults to the live environment rather than to `{}`. An empty mapping
    #: would compare equal to every environment, so forgetting to pass this
    #: would silently disable the staleness guard for precisely the caller who
    #: forgot — the opposite of what a default should do.
    environment: dict[str, str] = field(default_factory=runtime_environment)

    def __setstate__(self, state: dict[str, Any]) -> None:
        """Give fields added after a bundle was pickled their defaults.

        Unpickling restores `__dict__` without running dataclass defaults, so a bundle
        written before `references` existed (the committed one, ADR-0086) would load
        without the attribute and crash serving. Only the fields named in
        `_ADDED_AFTER_PICKLING` are filled: `environment` in particular must never be,
        because a live default would silently disable the staleness guard.
        """
        for name, default in _ADDED_AFTER_PICKLING.items():
            state.setdefault(name, default())
        self.__dict__.update(state)


def save_bundle(directory: Path, bundle: ModelBundle) -> None:
    """Write `bundle` into `directory`, creating it if it does not exist.

    Args:
        directory: Where the bundle's files go. Owned by us; anything already
            named `bundle.pickle` or `manifest.json` inside it is replaced.
        bundle: The fitted state to persist.
    """
    directory.mkdir(parents=True, exist_ok=True)
    manifest = {"version": bundle.version, "environment": bundle.environment}
    (directory / MANIFEST_FILE).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (directory / BUNDLE_FILE).write_bytes(pickle.dumps(bundle, protocol=pickle.HIGHEST_PROTOCOL))


def load_bundle(directory: Path) -> ModelBundle:
    """Read back the bundle `save_bundle` wrote into `directory`.

    Args:
        directory: A bundle directory **this project produced**. Never point
            this at an artefact from anywhere else; see the module docstring.

    Returns:
        The bundle, with every channel scoring exactly as it did when fitted.

    Raises:
        FileNotFoundError: If `directory` holds no bundle or no manifest.
        StaleBundleError: If the bundle was fitted under different versions of
            the libraries whose objects it contains.
        TypeError: If the file holds something other than a `ModelBundle`.
    """
    payload = directory / BUNDLE_FILE
    manifest_path = directory / MANIFEST_FILE
    if not payload.exists():
        raise FileNotFoundError(f"no model bundle at {payload}; run the training runner first")
    if not manifest_path.exists():
        raise FileNotFoundError(
            f"no manifest at {manifest_path}; a bundle that cannot describe itself "
            f"cannot be checked, and an unchecked bundle is not loaded"
        )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    _require_compatible(manifest.get("environment", {}), manifest_path)

    # Unpickling executes code, so this line is only safe because of what the
    # module docstring commits to: the bundle is built by our own training
    # runner, from data already in this repo, and is never fetched from
    # anywhere. The manifest check above has already run.
    loaded = pickle.loads(payload.read_bytes())
    if not isinstance(loaded, ModelBundle):
        raise TypeError(f"{payload} does not hold a ModelBundle, but a {type(loaded).__name__}")
    return loaded


def _require_compatible(recorded: dict[str, str], manifest_path: Path) -> None:
    """Raise unless every recorded library version matches the running one.

    Every mismatch is reported, not just the first: an environment that has
    drifted has usually drifted in more than one place, and fixing them one
    error message at a time is three more restarts than necessary.
    """
    live = runtime_environment()
    drifted = [
        f"{library}: bundle {was!r}, running {live.get(library, 'absent')!r}"
        for library, was in sorted(recorded.items())
        if live.get(library, "absent") != was
    ]
    if drifted:
        raise StaleBundleError(
            f"the bundle described by {manifest_path} was fitted under a different "
            f"environment and would not reconstruct to the model that was measured "
            f"({'; '.join(drifted)}). Refit it rather than loading it."
        )
