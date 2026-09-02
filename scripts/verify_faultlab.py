"""`make faultlab-verify` — the P2 gate (ROADMAP §9.4).

§9.4 names exactly six assertions, and each is checked here against the built
suites rather than against the code that built them:

1. determinism under seed
2. label completeness
3. base rate within tolerance
4. severity coverage across all bands
5. zero injection into the extreme holdout
6. `test/` hash matches the committed value

The distinction between checking the artefact and checking the builder matters.
Unit tests prove `build_suite` behaves; this proves the files a benchmark will
actually read are the ones it behaved into producing. A suite hand-edited after
the fact, half-written by an interrupted run, or left over from an older
scenario set passes every unit test and fails here.

Exit 0 if every suite passes, 1 otherwise, with one line per problem — all of
them, not just the first, so fixing a suite is one round trip.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

import polars as pl

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

from build_faultlab import (  # noqa: E402
    HOLDOUT_FILENAME,
    MANIFEST_FILENAME,
    SEAL_FILENAME,
    seal_digest,
)

from app.faultlab.labels import verify_label_completeness  # noqa: E402
from app.faultlab.scenarios import (  # noqa: E402
    BASE_RATE_RANGE,
    SUITES,
    build_suite,
    load_scenarios,
)
from app.schemas.common import FaultType, SeverityBand  # noqa: E402


def _check_checksums(suite_dir: Path, manifest: dict) -> list[str]:
    """Every file the manifest names is present and unchanged."""
    problems: list[str] = []
    for entry in manifest["stations"]:
        for kind in ("observations", "labels"):
            path = suite_dir / entry[kind]
            if not path.exists():
                problems.append(f"{path} is missing")
                continue
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual != entry[f"{kind}_sha256"]:
                problems.append(
                    f"{path} sha256 mismatch (manifest {entry[f'{kind}_sha256'][:12]}..., "
                    f"actual {actual[:12]}...)"
                )
    return problems


def _check_labels_and_coverage(suite_dir: Path, manifest: dict) -> list[str]:
    """§9.4 items 2, 3 and 4: completeness, base rate, severity coverage.

    Coverage is checked per station rather than across the suite as a whole. A
    suite-wide check would pass with one station carrying every mild fault and
    the other eight carrying none, which is not what "stratified" means when
    metrics are reported per station.
    """
    problems: list[str] = []
    low, high = BASE_RATE_RANGE

    for entry in manifest["stations"]:
        station = entry["station_id"]
        labels = pl.read_parquet(suite_dir / entry["labels"])

        problems.extend(f"{station}: {problem}" for problem in verify_label_completeness(labels))

        rate = float(entry["base_rate"])
        if not low <= rate <= high:
            problems.append(
                f"{station}: base rate {rate:.2%} outside §9.2's {low:.1%}-{high:.1%} — "
                "an inflated positive rate makes every metric look better"
            )
        recomputed = entry["faulted_rows"] / entry["rows"]
        if abs(recomputed - rate) > 1e-9:
            problems.append(
                f"{station}: manifest base rate {rate:.4f} disagrees with its own "
                f"faulted_rows/rows {recomputed:.4f}"
            )

        bands = set(labels["severity_band"].to_list())
        missing_bands = {b.value for b in SeverityBand} - bands
        if missing_bands:
            problems.append(
                f"{station}: severity bands {sorted(missing_bands)} absent — §9.2 makes "
                "stratification mandatory, and a missing band flatters the headline metric"
            )

        types = set(labels["fault_type"].to_list())
        missing_types = {f.value for f in FaultType} - types
        if missing_types:
            problems.append(f"{station}: fault types {sorted(missing_types)} never injected")

    return problems


def _check_holdout(suite_dir: Path) -> list[str]:
    """§9.4 item 5: not one label may overlap an extreme-event window.

    §9.2's reason, restated because it is the one most easily rationalised
    away: real extremes stay clean so EEPR measures *preservation*. A single
    injection inside a holdout turns the metric that makes this project
    distinctive into an ordinary detection score.
    """
    holdout_path = suite_dir / HOLDOUT_FILENAME
    if not holdout_path.exists():
        return [f"{holdout_path} is missing — the holdout must be recorded, not implied"]

    windows = json.loads(holdout_path.read_text(encoding="utf-8"))
    by_station: dict[str, list[tuple[str, str]]] = {}
    for window in windows:
        by_station.setdefault(window["station_id"], []).append((window["start"], window["end"]))

    problems: list[str] = []
    for labels_path in sorted(suite_dir.glob("*.labels.parquet")):
        labels = pl.read_parquet(labels_path)
        if labels.height == 0:
            continue
        station = str(labels["station_id"][0])
        for start, end in by_station.get(station, []):
            # Parsed in Python rather than through `str.to_datetime`: these are
            # offset-aware ISO strings, and Polars refuses to infer a format
            # for those inside an expression — correctly, since guessing would
            # shift a window silently.
            overlapping = labels.filter(
                (pl.col("t_start") < pl.lit(dt.datetime.fromisoformat(end)))
                & (pl.col("t_end") >= pl.lit(dt.datetime.fromisoformat(start)))
            )
            if overlapping.height:
                problems.append(
                    f"{station}: {overlapping.height} label(s) overlap the extreme-event "
                    f"holdout window {start}..{end} — §9.2 forbids injecting into it"
                )
    return problems


def _check_determinism(data_dir: Path, suite_dir: Path, manifest: dict) -> list[str]:
    """§9.4 item 1, checked the only way that means anything: rebuild and compare.

    One station is rebuilt from the clean data and its bytes compared against
    what is on disk. Asserting determinism by re-running the builder twice in
    one process would prove only that it is consistent with itself; this proves
    the committed artefact is the one the seeds produce.
    """
    entry = manifest["stations"][0]
    station = entry["station_id"]
    clean = data_dir / f"{station}.parquet"
    if not clean.exists():
        return [f"cannot verify determinism: {clean} is missing"]

    from app.faultlab.scenarios import select_extreme_holdout

    frame = pl.read_parquet(clean).sort("time")
    rebuilt = build_suite(
        frame,
        suite=SUITES[manifest["suite"]],
        scenarios=load_scenarios(),
        holdout=select_extreme_holdout(frame, station_id=station),
        max_base_rate=manifest["max_base_rate"],
    )
    on_disk = pl.read_parquet(suite_dir / entry["observations"])
    if not rebuilt.frame.equals(on_disk):
        return [
            f"{station}: rebuilding from seed {manifest['seed_range'][0]} does not "
            "reproduce the stored suite — §9.2 requires scenario + seed to give "
            "byte-identical output, so either the builder or the artefact has drifted"
        ]
    return []


def _check_seal(suite_dir: Path) -> list[str]:
    """§9.4 item 6. A changed digest means a sealed suite was modified."""
    seal_path = suite_dir / SEAL_FILENAME
    if not seal_path.exists():
        return [f"{seal_path} is missing — §9.3 requires test/'s hash to be committed"]
    committed = json.loads(seal_path.read_text(encoding="utf-8"))["digest"]
    actual = seal_digest(suite_dir)
    if actual != committed:
        return [
            f"SEALED SUITE MODIFIED: committed {committed[:12]}..., actual {actual[:12]}.... "
            "§1.1 forbids changing a sealed suite; every number measured against the "
            "old one is now unattributable"
        ]
    return []


def verify(out_root: Path, data_dir: Path) -> list[str]:
    problems: list[str] = []
    for suite_name, suite in SUITES.items():
        suite_dir = out_root / suite_name
        manifest_path = suite_dir / MANIFEST_FILENAME
        if not manifest_path.exists():
            problems.append(f"{manifest_path} is missing — run 'make faultlab' to build the suites")
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        problems.extend(_check_checksums(suite_dir, manifest))
        problems.extend(_check_labels_and_coverage(suite_dir, manifest))
        problems.extend(_check_holdout(suite_dir))
        problems.extend(_check_determinism(data_dir, suite_dir, manifest))
        if suite.sealed:
            problems.extend(_check_seal(suite_dir))
    return problems


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Verify FaultLab suites (ROADMAP §9.4).")
    parser.add_argument("--out-dir", default="benchmarks/scenarios")
    parser.add_argument("--data-dir", default="data/raw")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    problems = verify(Path(args.out_dir), Path(args.data_dir))
    if problems:
        print("faultlab-verify: FAILED", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print("faultlab-verify: determinism, labels, base rate, severity coverage, holdout")
    print("faultlab-verify: and the test/ seal all check out — OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
