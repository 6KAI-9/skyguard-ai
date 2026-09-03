"""Build §9.3's three scenario suites, and seal `test/`.

    python scripts/build_faultlab.py --data-dir data/raw --out-dir benchmarks/scenarios

For each station in the vendored data this writes, per suite:

* `<suite>/<station>.parquet`    — the faulted observations
* `<suite>/<station>.labels.parquet` — the ground truth (§9.2's nine fields)
* `<suite>/MANIFEST.json`        — checksums, row counts, achieved base rate
* `<suite>/HOLDOUT.json`         — the extreme-event windows, with reasons

and for `test/` additionally `test/SEAL.json`, the committed SHA-256 §9.3
requires. The suite files themselves are gitignored like `data/raw/`: they are
byte-reproducible from the seeds, so committing hundreds of megabytes to prove
what a hash already proves would be waste.

**On sealing.** §9.3: "The sealed test suite is opened exactly once, for the
final benchmark run. If you look at it during development and tune against it,
your numbers are a lie and a judge who asks 'how did you pick your threshold?'
will find it." A hash cannot stop anyone reading the files. What it does is make
*changing* them detectable, so a threshold quietly re-tuned after the fact
cannot be presented as one chosen in advance. `make faultlab-verify` fails if
the seal no longer matches.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import sys
from pathlib import Path

import polars as pl

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

from app.faultlab.labels import labels_to_frame  # noqa: E402
from app.faultlab.scenarios import (  # noqa: E402
    SUITES,
    build_suite,
    load_scenarios,
    select_extreme_holdout,
)

logger = logging.getLogger(__name__)

SEAL_FILENAME = "SEAL.json"
MANIFEST_FILENAME = "MANIFEST.json"
HOLDOUT_FILENAME = "HOLDOUT.json"


def _sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal_digest(suite_dir: Path) -> str:
    """One digest over every data file in a suite directory.

    Computed over `(relative name, file digest)` pairs in sorted order, so it
    is stable across machines and filesystem orderings, and changes if a file
    is added, removed, or edited. `SEAL.json` itself is excluded — a digest
    that covered the file recording it could never be written.
    """
    parts = [
        f"{path.name}:{_sha256_of(path)}"
        for path in sorted(suite_dir.glob("*.parquet"), key=lambda p: p.name)
    ]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


class SealConflictError(RuntimeError):
    """A rebuild would change a sealed suite, and permission was not given."""


_SEAL_NOTE = (
    "ROADMAP §9.3: opened exactly once, at P9. This digest is committed so a "
    "later edit is detectable."
)

#: Why the one legitimate re-seal happened, written into the file itself rather
#: than left to a commit message somebody has to go looking for.
_RESEAL_REASON = (
    "sigma_r re-derived from seasonally-adjusted persistence residuals and the "
    "suites regenerated — ADR-0015 §1 required this before any benchmark ran, "
    "and ADR-0017 carried it out. The superseded digest is recorded here so the "
    "replacement stays auditable."
)


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def write_seal(suite_dir: Path, *, built_at: str, reseal: bool = False) -> str:
    """Write, verify, or deliberately replace a suite's `SEAL.json`.

    Three outcomes, and the middle one is the point of the mechanism:

    * **Unsealed** — the digest is written and the suite is sealed.
    * **Sealed, bytes unchanged** — a no-op. Determinism means an ordinary
      rebuild reproduces the suite exactly, and rewriting `sealed_at` every
      time would make the file's own history meaningless.
    * **Sealed, bytes changed** — refused, unless `reseal` is given. §1.1
      forbids modifying a sealed suite; rebuilding it invalidates every number
      measured against the old one.

    A permitted re-seal records `supersedes` and `superseded_at`, because a
    re-seal that leaves no trace is indistinguishable from one that happened
    because the numbers came out badly.

    Returns:
        The digest now recorded for the suite.

    Raises:
        SealConflictError: The suite changed and `reseal` was not given.
    """
    digest = seal_digest(suite_dir)
    seal_path = suite_dir / SEAL_FILENAME

    if not seal_path.exists():
        _write_json(seal_path, {"digest": digest, "sealed_at": built_at, "note": _SEAL_NOTE})
        return digest

    existing = json.loads(seal_path.read_text(encoding="utf-8"))
    if existing["digest"] == digest:
        return digest

    if not reseal:
        raise SealConflictError(
            f"{suite_dir.name} is already sealed with a different digest. §1.1 forbids "
            f"modifying a sealed suite; rebuilding it would invalidate every number "
            f"measured against the old one. Committed {existing['digest'][:12]}, "
            f"rebuilt {digest[:12]}. If this replacement is deliberate, re-run with "
            f"--reseal, which records what it superseded."
        )

    _write_json(
        seal_path,
        {
            "digest": digest,
            "sealed_at": built_at,
            "supersedes": existing["digest"],
            "superseded_at": existing.get("sealed_at"),
            "reason": _RESEAL_REASON,
            "note": _SEAL_NOTE,
        },
    )
    return digest


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build FaultLab suites (ROADMAP §9.3).")
    parser.add_argument("--data-dir", default="data/raw")
    parser.add_argument("--out-dir", default="benchmarks/scenarios")
    parser.add_argument(
        "--reseal",
        action="store_true",
        help=(
            "Permit a sealed suite to be replaced, recording the digest it "
            "supersedes. Deliberate and rare: §9.3 seals test/ so that changing "
            "it is detectable. Never pass this to make a red gate green."
        ),
    )
    parser.add_argument(
        "--max-base-rate",
        type=float,
        default=0.05,
        help="§9.2 ceiling a stratified pass must fit under.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_arg_parser().parse_args(argv)
    data_dir = Path(args.data_dir)
    out_root = Path(args.out_dir)

    if args.reseal:
        logger.warning(
            "--reseal given: a rebuilt sealed suite will REPLACE its committed seal, "
            "recording what it superseded. Legitimate exactly once, and only before any "
            "benchmark has been measured against the old one."
        )

    stations = sorted(data_dir.glob("AWS-*.parquet"))
    if not stations:
        print(f"build_faultlab: no station data in {data_dir} — run 'make data' first")
        return 1

    scenarios = load_scenarios()
    built_at = dt.datetime.now(dt.UTC).isoformat()

    for suite_name, suite in SUITES.items():
        suite_dir = out_root / suite_name
        suite_dir.mkdir(parents=True, exist_ok=True)
        entries: list[dict[str, object]] = []
        holdout_records: list[dict[str, object]] = []

        for station_path in stations:
            station_id = station_path.stem
            frame = pl.read_parquet(station_path).sort("time")

            holdout = select_extreme_holdout(frame, station_id=station_id)
            holdout_records.extend(
                {
                    "station_id": window.station_id,
                    "start": window.start.isoformat(),
                    "end": window.end.isoformat(),
                    "reason": window.reason,
                }
                for window in holdout
            )

            try:
                result = build_suite(
                    frame,
                    suite=suite,
                    scenarios=scenarios,
                    holdout=holdout,
                    max_base_rate=args.max_base_rate,
                )
            except ValueError as exc:
                logger.error("%s/%s: %s", suite_name, station_id, exc)
                return 1

            observations = suite_dir / f"{station_id}.parquet"
            labels_path = suite_dir / f"{station_id}.labels.parquet"
            result.frame.write_parquet(observations)
            labels_to_frame(result.labels).write_parquet(labels_path)

            entries.append(
                {
                    "station_id": station_id,
                    "observations": observations.name,
                    "observations_sha256": _sha256_of(observations),
                    "labels": labels_path.name,
                    "labels_sha256": _sha256_of(labels_path),
                    "rows": result.total_rows,
                    "faulted_rows": result.faulted_rows,
                    "base_rate": result.base_rate,
                    "labels_emitted": len(result.labels),
                    "holdout_windows": len(holdout),
                    # §9.1: every magnitude is `k * sigma_r`. Recorded per
                    # station so the suite's parameters live in a generated
                    # file (§14.6) rather than only in an ADR's prose.
                    "sigma_r": result.sigma_r,
                }
            )
            logger.info(
                "%s/%s: %d labels, %d/%d rows faulted (%.2f%%), %d holdout windows",
                suite_name,
                station_id,
                len(result.labels),
                result.faulted_rows,
                result.total_rows,
                100 * result.base_rate,
                len(holdout),
            )

        (suite_dir / MANIFEST_FILENAME).write_text(
            json.dumps(
                {
                    "suite": suite_name,
                    "sealed": suite.sealed,
                    "seed_range": [suite.seed_start, suite.seed_end],
                    "built_at": built_at,
                    "max_base_rate": args.max_base_rate,
                    "stations": entries,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (suite_dir / HOLDOUT_FILENAME).write_text(
            json.dumps(holdout_records, indent=2) + "\n", encoding="utf-8"
        )

        if suite.sealed:
            try:
                digest = write_seal(suite_dir, built_at=built_at, reseal=args.reseal)
            except SealConflictError as error:
                logger.error("%s", error)
                return 1
            logger.info("%s: sealed at %s...", suite_name, digest[:12])

    logger.info("faultlab build complete: %d suites over %d stations", len(SUITES), len(stations))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
