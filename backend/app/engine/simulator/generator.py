"""The synthetic physics generator — the guaranteed fallback (ROADMAP §6.4).

§1.1 forbids blocking the build on network availability: this module exists so
that when Meteostat or NOAA ISD is unreachable, acquisition degrades to a loud
fallback instead of a stopped build. It also anchors the two testing-matrix
rows that need a real time series before any real dataset has been vendored —
FaultLab (P2) injects faults into *something*, and this is that something until
§6.1's acquisition ladder lands.

Physically coherent, not three independent random walks — §6.4 is explicit
that the naive version (three unrelated noise processes) makes every real
anomaly detector look artificially good, because nothing in the data pushes
back on an obviously wrong reading:

* **Temperature** — ``T(t) = Tbar(doy) + A_d(doy)*sin(2*pi*(h-h_peak)/24) +
  eps_syn(t)``, verbatim from §6.4, with ``eps_syn`` an AR(1) process at
  ``rho ~= 0.9`` hourly, not white noise.
* **Pressure** — a slow synoptic component plus the semidiurnal (S2)
  atmospheric tide, amplitude 1-2 hPa, maxima near 10:00 and 22:00 local solar
  time. See ``_pressure_series`` for why "slow synoptic random walk" is
  implemented as a mean-reverting process rather than a literal unbounded one.
* **Humidity** — vapour pressure ``e`` is the primitive state variable (§6.4's
  own instruction: generating RH directly and hoping it correlates with T
  would flatter the multivariate coherence channel on data that never posed a
  real test); ``RH = 100 * e / e_s(T)`` is derived from it, using
  ``physics.saturation_vapour_pressure`` so this module and Channel D can never
  disagree about what saturation means.

"Local solar time" is approximated as IST wall-clock time
(``units.DISPLAY_TIMEZONE``). A true solar-position calculation needs latitude,
longitude, and the equation of time; this project's scope is Indian AWS
stations, IST already anchors every other timestamp convention in the system
(§6.5), and a fallback generator's job is plausibility, not astronomy.

Deterministic under a seed, and per-station: ``derive_rng`` seeds each station
from a fixed-algorithm hash of ``(seed, station_id)`` rather than from Python's
built-in ``hash()``, which is salted per-process unless ``PYTHONHASHSEED`` is
pinned — using it here would make "deterministic under a seed" true on one
machine and false on the next, and would hand every station in a batch fallback
run the identical noise sequence if only ``seed`` varied by run.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import polars as pl

from app.engine.physics import saturation_vapour_pressure
from app.engine.units import DISPLAY_TIMEZONE, ensure_utc, is_valid_station_id, parse_iso8601_utc

__all__ = [
    "DEFAULT_START",
    "build_arg_parser",
    "derive_rng",
    "generate_series",
    "main",
]

#: A fixed epoch, not `datetime.now()`. The CLI's byte-reproducibility claim
#: (§6.4, CLAUDE.md) requires that omitting `--start` still be deterministic.
DEFAULT_START = dt.datetime(2020, 1, 1, tzinfo=dt.UTC)


def derive_rng(seed: int, station_id: str) -> np.random.Generator:
    """Build a deterministic, per-station random generator.

    Mixes ``seed`` and ``station_id`` through SHA-256 rather than Python's
    built-in ``hash()``, which is randomly salted per process unless
    ``PYTHONHASHSEED`` is fixed. A hash that is not reproducible across
    processes would make "deterministic under a seed" true only by accident.

    Args:
        seed: The top-level seed a caller supplies (the CLI's ``--seed``).
        station_id: The station this generator is for.

    Returns:
        A ``numpy.random.Generator`` seeded uniquely for this ``(seed,
        station_id)`` pair — the same pair always reproduces it; a different
        station under the same seed does not share its noise sequence.
    """
    digest = hashlib.sha256(f"{seed}:{station_id}".encode()).digest()
    # A `Generator` seed must fit in 32 bits for `default_rng`'s documented
    # range; 8 bytes of the digest give ample entropy without relying on
    # Python's own hash-randomisation.
    derived = int.from_bytes(digest[:8], "big") % (2**32)
    return np.random.default_rng(derived)


@dataclass(frozen=True, slots=True)
class _Params:
    """Generic climatological defaults for the fallback generator.

    Not calibrated to any real station — that calibration is what real
    vendored data (§6.1) replaces this with at P1's acquisition step. These
    exist only so the fallback is physically plausible, not so it matches a
    particular station's climate.
    """

    # --- Temperature ---
    t_annual_mean_c: float = 26.0
    t_annual_amplitude_c: float = 7.0
    #: Day of year the annual cycle peaks — late May, the pre-monsoon hot
    #: season across much of the Indian plains.
    t_annual_peak_doy: float = 145.0
    t_diurnal_amplitude_mean_c: float = 8.0
    #: The diurnal range narrows somewhat near the annual peak (more humid,
    #: hazier air holds heat overnight) and widens in the drier season.
    t_diurnal_amplitude_seasonal_swing_c: float = 2.0
    #: The roadmap's own `h_peak`, in its literal `sin(2*pi*(h-h_peak)/24)`
    #: form. `sin` peaks a quarter-period (6h) after its zero-crossing, so
    #: `h_peak = 9` puts the *actual* daily maximum at 15:00 local solar
    #: time — mid-afternoon, after the thermal lag that follows solar noon.
    t_diurnal_h_peak: float = 9.0
    #: ROADMAP §6.4: "rho ~= 0.9 hourly", stated explicitly, not tuned.
    t_ar1_rho: float = 0.9
    t_ar1_sigma_c: float = 1.0

    # --- Pressure ---
    p_annual_mean_hpa: float = 1013.0
    #: Mean-reversion rate for the "slow synoptic" component. At rho=0.995 the
    #: process's memory (its 1/e decorrelation time, 1/(1-rho) hours) is about
    #: 200 hours, roughly 8 days — the timescale real synoptic weather systems
    #: evolve on. See `_pressure_series` for why this is mean-reverting rather
    #: than a literal unbounded random walk.
    p_ar1_rho: float = 0.995
    p_ar1_sigma_hpa: float = 0.3
    p_tide_amplitude_hpa: float = 1.5
    #: Local solar hour the S2 tide peaks. A 12-hour-period cosine centred
    #: here also peaks at 22:00, matching §6.4's "maxima near 10:00 and
    #: 22:00" without a second term.
    p_tide_peak_hour: float = 10.0
    #: Hard structural ceiling on the per-hour pressure change, strictly below
    #: the `|dP/dt| < 10 hPa/h` property. This is a clamp, not a statistical
    #: hope: with the sigma above, a step this large is already many standard
    #: deviations out, but "very unlikely" is not what a property test that
    #: hunts adversarial seeds accepts as a proof.
    p_max_hourly_delta_hpa: float = 9.5

    # --- Humidity (via vapour pressure) ---
    #: log(e) is the AR(1) state, so e itself can never reach zero or go
    #: negative regardless of the noise draw — the structural guarantee behind
    #: `0 < RH`, matching how `physics.py` reasons about its own domain.
    e_log_mean_hpa: float = math.log(15.0)
    e_ar1_rho: float = 0.98
    e_ar1_sigma_log: float = 0.05
    #: The floor `RH` is clamped to. Real deserts rarely report below about
    #: 1%; this sits comfortably above `physics.MIN_RELATIVE_HUMIDITY_PERCENT`
    #: (ADR-0011), so the generator can never itself produce the value that
    #: floor exists to reject.
    rh_min_percent: float = 1.0


_PARAMS = _Params()


def _local_solar_hour(moment: dt.datetime) -> float:
    """Approximate local solar hour as IST wall-clock time (see module
    docstring for why this substitutes for a true solar-position model).
    """
    local = moment.astimezone(DISPLAY_TIMEZONE)
    return local.hour + local.minute / 60.0 + local.second / 3600.0


def _day_of_year(moment: dt.datetime) -> int:
    return moment.astimezone(DISPLAY_TIMEZONE).timetuple().tm_yday


def _ar1_series(rng: np.random.Generator, n: int, *, rho: float, sigma: float) -> np.ndarray:
    """A zero-mean, unit-variance-parameterised AR(1) process of length ``n``.

    Starts from the process's own stationary distribution
    (``N(0, sigma^2 / (1 - rho^2))``) rather than cold at zero, so the first
    samples are statistically representative of the whole series instead of an
    artificially calm opening.
    """
    values = np.empty(n, dtype=np.float64)
    stationary_sigma = sigma / math.sqrt(1.0 - rho**2)
    values[0] = rng.normal(0.0, stationary_sigma)
    shocks = rng.normal(0.0, sigma, size=n - 1) if n > 1 else np.empty(0)
    for i in range(1, n):
        values[i] = rho * values[i - 1] + shocks[i - 1]
    return values


def _temperature_series(rng: np.random.Generator, hours: Sequence[dt.datetime]) -> np.ndarray:
    """§6.4's temperature formula, verbatim, plus AR(1) synoptic noise."""
    doy = np.array([_day_of_year(h) for h in hours], dtype=np.float64)
    local_hour = np.array([_local_solar_hour(h) for h in hours], dtype=np.float64)

    annual_phase = 2 * math.pi * (doy - _PARAMS.t_annual_peak_doy) / 365.25
    t_bar = _PARAMS.t_annual_mean_c + _PARAMS.t_annual_amplitude_c * np.cos(annual_phase)
    a_d = (
        _PARAMS.t_diurnal_amplitude_mean_c
        - _PARAMS.t_diurnal_amplitude_seasonal_swing_c * np.cos(annual_phase)
    )
    diurnal_phase = 2 * math.pi * (local_hour - _PARAMS.t_diurnal_h_peak) / 24
    diurnal = a_d * np.sin(diurnal_phase)

    noise = _ar1_series(rng, len(hours), rho=_PARAMS.t_ar1_rho, sigma=_PARAMS.t_ar1_sigma_c)
    result: np.ndarray = t_bar + diurnal + noise
    return result


def _pressure_series(rng: np.random.Generator, hours: Sequence[dt.datetime]) -> np.ndarray:
    """Slow synoptic baseline plus the S2 semidiurnal tide (§6.4).

    "Slow synoptic random walk" is implemented as a mean-reverting AR(1)
    process rather than a literal unbounded random walk. §6.4's own property
    test requires ``|dP/dt| < 10 hPa/h`` to hold *for any seed and any
    duration*; a true random walk has no long-run bound, so over a long enough
    duration a large enough excursion is not merely possible but eventually
    certain under some seed. Mean reversion at ``rho ~= 0.995`` behaves exactly
    like a random walk on the timescale of hours to days — which is what makes
    it look, and feel, "slow synoptic" — while staying bounded over a year, six
    months, or any duration a caller asks for.

    The per-hour delta is additionally clamped to
    ``_PARAMS.p_max_hourly_delta_hpa`` as a structural guarantee, not a
    statistical one: a property test that hunts for the seed that breaks a
    bound does not accept "very unlikely" as a proof.
    """
    local_hour = np.array([_local_solar_hour(h) for h in hours], dtype=np.float64)
    tide_phase = 2 * math.pi * (local_hour - _PARAMS.p_tide_peak_hour) / 12
    tide = _PARAMS.p_tide_amplitude_hpa * np.cos(tide_phase)

    synoptic = _ar1_series(rng, len(hours), rho=_PARAMS.p_ar1_rho, sigma=_PARAMS.p_ar1_sigma_hpa)
    raw = _PARAMS.p_annual_mean_hpa + synoptic + tide

    clamp = _PARAMS.p_max_hourly_delta_hpa
    deltas = np.clip(np.diff(raw), -clamp, clamp)
    result = np.empty_like(raw)
    result[0] = raw[0]
    result[1:] = raw[0] + np.cumsum(deltas)
    return result


def _humidity_series(
    rng: np.random.Generator, hours: Sequence[dt.datetime], temperature: np.ndarray
) -> np.ndarray:
    """Derive ``RH`` from a primitive vapour-pressure state, per §6.4."""
    log_e = _PARAMS.e_log_mean_hpa + _ar1_series(
        rng, len(hours), rho=_PARAMS.e_ar1_rho, sigma=_PARAMS.e_ar1_sigma_log
    )
    e = np.exp(log_e)
    e_s = np.array([saturation_vapour_pressure(t) for t in temperature], dtype=np.float64)
    rh = 100.0 * e / e_s
    result: np.ndarray = np.clip(rh, _PARAMS.rh_min_percent, 100.0)
    return result


def generate_series(
    station_id: str,
    *,
    days: int,
    seed: int,
    start: dt.datetime = DEFAULT_START,
) -> pl.DataFrame:
    """Generate an hourly synthetic observation series for one station.

    Args:
        station_id: The station identifier (``AWS-###``, §6.5).
        days: Span of the series in days. Must be positive; the series has
            ``days * 24`` hourly rows.
        seed: Deterministic seed. The same ``(station_id, days, seed, start)``
            always reproduces the same series exactly.
        start: The first timestamp. Defaults to `DEFAULT_START` rather than
            "now" so the CLI's determinism holds even with `--start` omitted.

    Returns:
        A `polars.DataFrame` with columns ``station_id``, ``time`` (UTC),
        ``temperature`` (degC), ``pressure`` (hPa), ``humidity`` (%RH) — §2's
        three measured variables and nothing else.

    Raises:
        ValueError: If ``days`` is not positive, or ``start`` is naive (§6.5).
    """
    if days <= 0:
        raise ValueError(f"days must be positive, got {days}")
    start = ensure_utc(start)

    hours = [start + dt.timedelta(hours=i) for i in range(days * 24)]
    rng = derive_rng(seed, station_id)

    temperature = _temperature_series(rng, hours)
    pressure = _pressure_series(rng, hours)
    humidity = _humidity_series(rng, hours, temperature)

    return pl.DataFrame(
        {
            "station_id": [station_id] * len(hours),
            "time": hours,
            "temperature": temperature,
            "pressure": pressure,
            "humidity": humidity,
        }
    )


def _validate_station_id(value: str) -> str:
    """`argparse` type= hook reusing `units.is_valid_station_id` rather than
    re-validating (§6.5: one module parses a unit's rules).
    """
    if not is_valid_station_id(value):
        raise argparse.ArgumentTypeError(f"{value!r} is not a valid AWS-### station id")
    return value


def build_arg_parser() -> argparse.ArgumentParser:
    """Build the CLI parser for §6.4's literal example invocation, plus the
    ``--out`` and ``--start`` this module adds to make the CLI usable.
    """
    parser = argparse.ArgumentParser(
        prog="generator.py",
        description="Generate a physically-coherent synthetic AWS observation series (ROADMAP §6.4).",
    )
    parser.add_argument("--station", required=True, type=_validate_station_id)
    parser.add_argument("--days", required=True, type=int)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--out", required=True, help="Path to write the Parquet output to.")
    parser.add_argument(
        "--start",
        default=None,
        help="ISO 8601 UTC start timestamp. Defaults to a fixed epoch, not the current time.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point: ``generator.py --station AWS-042 --days 365 --seed 42
    --out path.parquet`` (§6.4).
    """
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    start = parse_iso8601_utc(args.start) if args.start is not None else DEFAULT_START
    df = generate_series(args.station, days=args.days, seed=args.seed, start=start)
    df.write_parquet(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
