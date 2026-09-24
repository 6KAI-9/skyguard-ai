"""`sigma_r`: the change scales the bundle's diagnostics divide by, and the seal check.

Split out of `train_bundle.py` (P9), which had grown past §8's 400-line ceiling.
Moved verbatim: the estimator, the vapour-pressure derivation and the refusal to
build against a drifted seal are unchanged, and `train_bundle` re-exports the
public names so no caller moved.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

import polars as pl  # noqa: E402

from app.engine.physics import vapour_pressure  # noqa: E402
from app.engine.qc_layer0 import evaluate_range  # noqa: E402
from app.faultlab.residual_scale import seasonal_persistence_scale  # noqa: E402
from app.schemas.common import QCFlag, Variable  # noqa: E402

__all__ = ["SealMismatchError", "frozen_scales", "scales_for"]


class SealMismatchError(RuntimeError):
    """A recomputed `sigma_r` no longer reproduces the sealed suites' manifest."""


def frozen_scales(selection_dir: Path) -> dict[str, dict[str, float]]:
    """The `sigma_r` the sealed suites were parameterised by, per station."""
    manifest = json.loads((selection_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    return {entry["station_id"]: entry["sigma_r"] for entry in manifest["stations"]}


def scales_for(
    raw_dir: Path,
    stations: list[str],
    *,
    frozen: dict[str, dict[str, float]] | None,
) -> dict[str, dict[str, float]]:
    """The four per-variable change scales each station's diagnostics divide by.

    §12.1's tree and §12.2's attribution both take `scales` as an input and
    compare the standardised result against cut points they share. Shared cut
    points are only meaningful if the scales are commensurable, so all four come
    from one estimator — `seasonal_persistence_scale`, the one ADR-0017 settled
    on and the one the sealed suites were built with.

    Vapour pressure has no frozen value because FaultLab does not inject into a
    derived variable, so it is derived here from `e` on the same clean record by
    the same estimator. Attribution had no caller before P7, which is why this
    is the first place the question has had to be answered.

    Args:
        raw_dir: The un-injected record; the same source the channels fit on.
        stations: Which stations to derive scales for.
        frozen: The sealed `sigma_r` to verify against, or `None` to skip the
            check when no sealed suite is in play.

    Returns:
        `{station: {variable: scale}}` over the three measured variables and
        `vapour_pressure`.

    Raises:
        SealMismatchError: If a recomputed measured-variable scale does not
            reproduce `frozen` exactly.
    """
    derived: dict[str, dict[str, float]] = {}
    for station in stations:
        frame = pl.read_parquet(raw_dir / f"{station}.parquet")
        scales = {
            variable: seasonal_persistence_scale(frame[variable].to_list())
            for variable in ("temperature", "pressure", "humidity")
        }
        scales["vapour_pressure"] = seasonal_persistence_scale(
            [
                _vapour_pressure_or_none(t, h)
                for t, h in zip(
                    frame["temperature"].to_list(), frame["humidity"].to_list(), strict=True
                )
            ]
        )

        if frozen is not None:
            _require_seal(station, scales, frozen.get(station, {}))

        derived[station] = scales
    return derived


def _vapour_pressure_or_none(temperature: float | None, humidity: float | None) -> float | None:
    """`e` for one reading, or `None` where the pair cannot physically produce one.

    A reading Layer-0 would not pass is not a reading a **clean-record** scale
    should be fitted on, so it is skipped exactly as a null is —
    `seasonal_persistence_scale` drops the windows that span it and nothing else.

    This is not hypothetical. Two of the nine vendored stations carry a single
    relative humidity of exactly zero, which §10.1 classes as suspect because it
    does not occur at the surface, and which `physics.vapour_pressure` therefore
    refuses outright. One such reading in a four-year record took down the whole
    network fit.

    Skipped rather than clamped: substituting the nearest admissible value would
    invent a reading, and `sigma_r` is the parameter every injected magnitude in
    every sealed suite was multiplied by.

    The admissible range is read from §10.1's own QC rather than restated here,
    so this function and the unit layer cannot disagree about what a valid
    reading is.
    """
    if temperature is None or humidity is None:
        return None
    if evaluate_range(temperature, Variable.TEMPERATURE) is not QCFlag.GOOD:
        return None
    if evaluate_range(humidity, Variable.HUMIDITY) is not QCFlag.GOOD:
        return None
    return vapour_pressure(temperature, humidity)


def _require_seal(station: str, scales: dict[str, float], sealed: dict[str, float]) -> None:
    """Raise unless every sealed scale is reproduced exactly.

    Exactly, not approximately: these are the parameters every injected
    magnitude in every sealed suite was multiplied by, and a bundle built
    against drifted ones would be calibrated to magnitudes that no longer
    describe the suites it was measured on.
    """
    drifted = [
        f"{variable}: sealed {was!r}, recomputed {scales[variable]!r}"
        for variable, was in sorted(sealed.items())
        if variable in scales and scales[variable] != was
    ]
    if drifted:
        raise SealMismatchError(
            f"{station}: the recomputed sigma_r no longer reproduces the sealed manifest "
            f"({'; '.join(drifted)}). Either the record or the estimator has moved, and "
            f"the sealed suites cannot be re-sealed to match (ADR-0017)."
        )
