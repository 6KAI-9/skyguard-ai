# ERA5 Pressure Corroboration Channel — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a sixth evidence channel, **F — reanalysis**, that compares each station's pressure
with ERA5 reanalysis at its coordinates, so an isolated pressure calibration offset — detected at
chance today (ADR-0085) — is detected; decide whether it ships by criteria fixed in advance.

**Architecture:** ERA5 mean-sea-level pressure is fetched once per station from Open-Meteo's
archive API (§6.1 source 3, no key) and vendored like `data/raw/`. It enters the engine as a
**reference column** (`era5_pressure_msl`) left-joined onto the feature frame by time — never a
model feature, so channels A–E and the root-cause model cannot see it. Channel F learns each
station's hour-of-day bias against ERA5 on the clean record, then scores the trailing 24-hour
median of the de-biased difference. Where no reference exists (after the vendored period, or
within ERA5's publication lag) the column is null and F is silent — the contract's existing
meaning of `None`. The learned fusion gets six channels; the fixed-weight variant stays the
five-channel transparent baseline.

**Tech Stack:** Python 3.12, Polars, stdlib `urllib` (no new dependency), `uv`, GNU make;
Next.js/TypeScript for one label; `openapi-typescript` for the regenerated client.

**Spec:** `docs/ROADMAP.md` §10.6 (reanalysis corroboration), §6.1 source 3, §9.1
(`CALIBRATION_OFFSET`), §11.1, §14.6; ADR-0006, ADR-0018, ADR-0084, ADR-0085, ADR-0086; this
plan's own pre-registration, ADR-0088 (Task 1).

## Global Constraints

- **ADR-0088 is committed before any code or data** (Task 1). Nothing it fixes may change after
  the first run except by a new ADR that says why.
- **Development and the ship decision use unsealed data only**: the clean record (the
  ADR-0084 isolated-offset measure) and `val`. `test` is opened once more, by `make bench-all`
  in Task 8, and reported as the second run **beside** the first, never replacing it.
- **Never modify `data/raw/` or `benchmarks/scenarios/test/`**; `make faultlab-verify` exits 0
  before and after. The reference is joined at feature time, so no suite file changes.
- **Never hand-write a metric into a document**; `scripts/check_number_provenance.py` passes.
- **No new dependency**: HTTP via `urllib.request`; the Fisher test via `math.comb`.
- Channels A–E, their fits and the fixed-weight variant must be **byte-for-byte unchanged**:
  their run-2 rows must equal run 1's (verified in Task 8).
- Files under 400 lines; conventional commits; attribution line on every commit; UTC,
  timezone-aware timestamps; write every generated file with `newline="\n"`.

## Review Focus

- **No reference for a row** (live data after 2024-12-31; ERA5's ~5-day lag in operations; a
  station missing from the manifest in serving) — F must be silent (`None`), fusion treats it as
  zero evidence, `detection_confidence` drops, nothing raises. Pinned in Task 4 and Task 6.
- **A timezone slip** (Open-Meteo returns local time unless told `GMT`; a 5.5 h shift makes the
  difference track the semidiurnal tide) — the request pins `timezone=GMT`, the parser attaches
  UTC, and the recorded agreement median must be small. Pinned in Task 2.
- **The reference column leaking into a model** — Isolation Forest (`feature_columns`) and the
  stage-2 root-cause model (`model_columns`) read every numeric column. Pinned in Task 3.
- **The fixed-weight variant picking up F** — five scripts pass `tuple(EvidenceChannel)` to it;
  with a sixth member it would raise `KeyError`, or, if a weight were added, silently change the
  baseline. Pinned by a source-level test in Task 4.
- **Station pressure that is itself model-filled** (Meteostat gap-fills from several feeds): rows
  near-identical to ERA5 would make agreement look better than it is. Disclosed per station in the
  manifest's `agreement` block, Task 2.

---

### Task 1: Pre-register the channel and its ship criteria (ADR-0088)

**Files:**
- Modify: `docs/DECISIONS.md` (append ADR-0088)
- Modify: `docs/STATE.md` (a "Post-P9: ERA5 pressure corroboration" ledger)

**Interfaces:** Produces the constants every later task uses:
`WINDOW_HOURS = 24`, `MIN_WINDOW_SAMPLES = 12`, `BIAS_MIN_SAMPLES_PER_HOUR = 30`,
`SCALE_QUANTILE = 0.999`, `REFERENCE_COLUMN = "era5_pressure_msl"`, the fetch period
`2021-01-01..2024-12-31`, and the two ship criteria.
<!-- threshold: pre-registered inputs chosen before any run, not measurements -->

- [ ] **Step 1: Append ADR-0088** to `docs/DECISIONS.md`, verbatim:

```markdown

## ADR-0088 — pre-registered: an ERA5 pressure corroboration channel, and when it ships

**Date:** 2026-09-26

**Status:** Accepted, and **pre-registered**: committed before the data, the code or any run it
describes exist, as ADR-0084 was. Nothing below may change after the first run except by a new
ADR that says why. **Human decision (2026-09-26):** build §10.6's reanalysis corroboration for
pressure, the variable ADR-0085 found detected at chance.

**Context.** ADR-0085: an isolated pressure calibration offset is detected at exactly the chance
rate in every band. An offset is invisible from the station's own record (§9.1: it "only reveals
itself against a baseline or a neighbour"); neighbours are too far apart at nine stations and §2
cut spatial interpolation. ERA5 reanalysis is an independent estimate at every station. Checked on
2026-09-26 for AWS-001, January 2024: station minus ERA5 mean-sea-level pressure had a median near
zero and a robust hourly spread near one hectopascal; the vendored pressure is MSL
(`DATASET_CARD.md`), so the two compare directly.

**1. The reference.** Open-Meteo's archive API (§6.1 source 3; no key), `models=era5`,
`hourly=pressure_msl`, `timezone=GMT`, at each station's coordinates from
`data_acquisition.STATIONS`, for 2021-01-01 to 2024-12-31. Vendored to `data/era5/<station>.parquet`
(gitignored, like `data/raw/`) with `data/ERA5_MANIFEST.json` (committed): URL, SHA-256, row
count, retrieval time, and an `agreement` block per station — median and robust spread of station
minus ERA5 on the clean record, and the fraction of rows within 0.05 hPa, disclosed so a station
whose pressure is itself model-filled is visible. The fetch is development-time only; the demo
never fetches (ADR-0086), and the served bundle carries the reference.

**2. The channel (F, `reanalysis`).** Pressure only. `d = pressure − era5_pressure_msl`. Fit on
the clean record: a bias per UTC hour of day, `b[h] = median(d | hour h)`, falling back to the
overall median for an hour with fewer than 30 samples; `r = d − b[hour]`; `m` = trailing median of
`r` over 24 rows requiring at least 12 non-null; scale = the 99.9th percentile of `|m|` on the
clean record. Score: `saturate(|m|, scale)` (0.5 at the edge of what the healthy station showed).
`None` wherever `m` is null — no reference, or too little of it. Evidence: `m` as
`reanalysis_offset_hpa`. Trailing windows only, so the no-leakage property holds.

**3. Where it goes.** A reference column is never a model feature: `feature_columns` and the
root-cause model's column selection exclude it, so channels A–E and stage 2 are unchanged. The
**learned** fusion (and everything built on it: guard, calibration, holdout, ISD, the bundle)
gets six channels. The **fixed-weight** variant stays §11.1's five-channel baseline, unchanged:
choosing a sixth blueprint weight would be a judgement with nothing to measure it against. The
ablation adds `minus_reanalysis` for the learned variant only. `EvidenceScores` gains an additive
`reanalysis` field (silent is sent as 0.0, the existing convention).

**4. Ship criteria — decided on unsealed data only.** Measured by ADR-0084's isolated-offset
protocol, unchanged, run by `make bench-all` against the retrained bundle:

- **(a) Detection.** For **pressure** in each of the **moderate, severe and gross** bands, the
  detection rate exceeds the chance rate in the same windows with a one-sided Fisher exact
  p < 0.05 (27 events per cell). The mild band is not required; it is expected to stay near
  chance and is reported either way.
- **(b) No new false alarms.** The pooled chance rate over all twelve variable × band cells is at
  most the first run's (`20260925T175200Z-isolated_offsets.json`) plus 0.02 absolute.

Both hold → F ships: the bundle is committed per ADR-0086 and `BENCHMARKS.md` shows the second
run. Either fails → F stays in the code as a documented, tested, **unenabled** path (§10.6's own
wording), removed from the channel registry, and the served bundle and benchmarks revert to five
channels. No parameter above is tuned in response to either outcome.

**5. Divergence from §10.6, recorded.** §10.6 says to ship "only if it measurably reduces FAR on
the clean holdout". That criterion was written for reanalysis as a *corroborator of genuine
events*; this channel's purpose is *recall on offsets*, so criterion (a) is the primary test and
criterion (b) is a non-inferiority bound on false alarms instead of a required reduction.

**6. The second opening of `test`.** `test` was opened once, at `929cf7c` (P9). This change is
made *because of* what that run showed, so re-scoring `test` is a second run and is reported as
one: `BENCHMARKS.md` names the earlier complete run beside the current one, and every first-run
results file stays committed. Nothing in this ADR was chosen by looking at `test`.

**7. What remains human.** §14.4's clean-data false-alarm audit is redone on the new
`audit_sample` if F ships, because a changed model flags different rows.
```

- [ ] **Step 2: Add the ledger to `docs/STATE.md`**, directly under the "After the phase gate" list:

```markdown
**Post-P9: ERA5 pressure corroboration** (plan `docs/plans/2026-09-26-era5-pressure-channel.md`,
pre-registered in ADR-0088):

- [x] Pre-registration (ADR-0088), before any code or data.
- [ ] ERA5 references fetched, vendored and verified.
- [ ] The reference column, excluded from every model's features.
- [ ] Channel F, with the fixed-weight variant held at five channels.
- [ ] Contract, client, label and narrative.
- [ ] Serving carries the reference.
- [ ] Pre-registered decision and run history in the report.
- [ ] Second run, decision, findings (ADR-0089).
- [ ] Human: the clean-data false-alarm audit on the new sample (if F ships).
```

- [ ] **Step 3: Verify** — `uv run python scripts/check_number_provenance.py` → exit 0.

- [ ] **Step 4: Commit** — `docs: ADR-0088 pre-registers the ERA5 pressure channel and when it ships`.

---

### Task 2: Fetch, vendor and verify the ERA5 references

**Files:**
- Create: `scripts/fetch_era5.py`
- Create: `backend/tests/unit/test_fetch_era5.py`
- Modify: `Makefile` (`data-era5` target; `data-verify` also runs `fetch_era5.py --verify`; `.PHONY`)
- Modify: `.gitignore` (`data/era5/`)
- Modify: `docs/DATASET_CARD.md` (an "ERA5 reference (source 3)" section)
- Produces (committed): `data/ERA5_MANIFEST.json`

**Interfaces:**
- Consumes: `data_acquisition.STATIONS: tuple[StationSpec, ...]` (`station_id`, `latitude`, `longitude`).
- Produces: `data/era5/<station_id>.parquet` with columns `time: Datetime("us","UTC")`,
  `era5_pressure_msl: Float64`, hourly, ascending; `fetch_era5.build_url(spec, start, end) -> str`;
  `fetch_era5.parse_archive(payload: dict) -> pl.DataFrame`;
  `fetch_era5.agreement(station: pl.DataFrame, reference: pl.DataFrame) -> dict[str, float]`;
  `fetch_era5.ERA5_DIR = Path("data/era5")`; `fetch_era5.MANIFEST = Path("data/ERA5_MANIFEST.json")`.

- [ ] **Step 1: Write the failing tests** — `backend/tests/unit/test_fetch_era5.py`:

```python
"""ADR-0088 §1: the ERA5 reference is fetched as UTC hectopascals, and its agreement disclosed."""

from __future__ import annotations

import datetime as dt

import fetch_era5
import polars as pl
import pytest
from data_acquisition import STATIONS

UTC = dt.UTC


def _payload(values: list[float | None], unit: str = "hPa") -> dict[str, object]:
    times = [f"2024-01-01T{h:02d}:00" for h in range(len(values))]
    return {
        "hourly_units": {"pressure_msl": unit},
        "hourly": {"time": times, "pressure_msl": values},
    }


def test_the_request_asks_for_era5_in_utc_at_the_station() -> None:
    url = fetch_era5.build_url(STATIONS[0], dt.date(2021, 1, 1), dt.date(2024, 12, 31))

    assert "models=era5" in url
    assert "hourly=pressure_msl" in url
    assert "timezone=GMT" in url
    assert f"latitude={STATIONS[0].latitude}" in url
    assert "start_date=2021-01-01" in url and "end_date=2024-12-31" in url


def test_times_are_parsed_as_utc_and_nulls_survive() -> None:
    frame = fetch_era5.parse_archive(_payload([1010.0, None, 1011.5]))

    assert frame.schema == {"time": pl.Datetime("us", "UTC"), "era5_pressure_msl": pl.Float64}
    assert frame["time"][0] == dt.datetime(2024, 1, 1, 0, tzinfo=UTC)
    assert frame["era5_pressure_msl"].to_list() == [1010.0, None, 1011.5]


def test_a_payload_in_another_unit_is_refused() -> None:
    with pytest.raises(ValueError, match="hPa"):
        fetch_era5.parse_archive(_payload([101000.0], unit="Pa"))


def test_agreement_reports_centre_spread_and_near_identical_rows() -> None:
    times = [dt.datetime(2024, 1, 1, h, tzinfo=UTC) for h in range(4)]
    station = pl.DataFrame({"time": times, "pressure": [1010.0, 1011.0, 1012.0, 1013.0]})
    reference = pl.DataFrame({"time": times, "era5_pressure_msl": [1010.0, 1010.0, 1010.0, 1010.0]})

    summary = fetch_era5.agreement(station, reference)

    assert summary["rows"] == 4
    assert summary["median_hpa"] == pytest.approx(1.5)
    assert summary["near_identical_fraction"] == pytest.approx(0.25)
    assert summary["robust_spread_hpa"] > 0
```

- [ ] **Step 2: Run** — `uv run pytest backend/tests/unit/test_fetch_era5.py -q` → FAIL, `ModuleNotFoundError: fetch_era5`.

- [ ] **Step 3: Implement `scripts/fetch_era5.py`:**

```python
"""Fetch and vendor ERA5 mean-sea-level pressure at each station (ADR-0088 §1).

Usage::

    uv run python scripts/fetch_era5.py            # fetch what is missing, write the manifest
    uv run python scripts/fetch_era5.py --verify   # checksums against data/ERA5_MANIFEST.json

Source 3 of §6.1: Open-Meteo's archive API, `models=era5`, no key. Development time only —
the demo never fetches (ADR-0086); the served bundle carries the reference.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import polars as pl

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

from data_acquisition import STATIONS, StationSpec  # noqa: E402

ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
START, END = dt.date(2021, 1, 1), dt.date(2024, 12, 31)
ERA5_DIR = Path("data/era5")
MANIFEST = Path("data/ERA5_MANIFEST.json")
RAW_DIR = Path("data/raw")
LICENCE = "ERA5 (Copernicus C3S) via Open-Meteo, CC BY 4.0 - cite Hersbach et al. (2020) and open-meteo.com"
NEAR_IDENTICAL_HPA = 0.05


def build_url(spec: StationSpec, start: dt.date, end: dt.date) -> str:
    query = {
        "latitude": spec.latitude,
        "longitude": spec.longitude,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "hourly": "pressure_msl",
        "models": "era5",
        "timezone": "GMT",
    }
    return f"{ARCHIVE}?{urllib.parse.urlencode(query)}"


def parse_archive(payload: dict[str, Any]) -> pl.DataFrame:
    unit = payload["hourly_units"]["pressure_msl"]
    if unit != "hPa":
        raise ValueError(f"expected pressure_msl in hPa, got {unit!r}")
    hourly = payload["hourly"]
    return pl.DataFrame(
        {
            "time": [dt.datetime.fromisoformat(t).replace(tzinfo=dt.UTC) for t in hourly["time"]],
            "era5_pressure_msl": hourly["pressure_msl"],
        },
        schema={"time": pl.Datetime("us", "UTC"), "era5_pressure_msl": pl.Float64},
    )


def agreement(station: pl.DataFrame, reference: pl.DataFrame) -> dict[str, float]:
    """Station minus ERA5 on shared rows: centre, robust spread, near-identical fraction."""
    joined = station.select("time", "pressure").join(reference, on="time", how="inner").drop_nulls()
    diff = joined["pressure"] - joined["era5_pressure_msl"]
    median = float(diff.median())  # type: ignore[arg-type]
    mad = float((diff - median).abs().median())  # type: ignore[arg-type]
    return {
        "rows": joined.height,
        "median_hpa": median,
        "robust_spread_hpa": 1.4826 * mad,
        "near_identical_fraction": float((diff.abs() <= NEAR_IDENTICAL_HPA).mean()),
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch() -> int:
    (_REPO_ROOT / ERA5_DIR).mkdir(parents=True, exist_ok=True)
    entries = {}
    for spec in STATIONS:
        out = _REPO_ROOT / ERA5_DIR / f"{spec.station_id}.parquet"
        url = build_url(spec, START, END)
        if not out.exists():
            with urllib.request.urlopen(url, timeout=120) as response:  # noqa: S310
                frame = parse_archive(json.load(response))
            frame.write_parquet(out)
        frame = pl.read_parquet(out)
        station = pl.read_parquet(_REPO_ROOT / RAW_DIR / f"{spec.station_id}.parquet")
        entries[spec.station_id] = {
            "path": (ERA5_DIR / out.name).as_posix(),
            "url": url,
            "sha256": _sha256(out),
            "rows": frame.height,
            "agreement": agreement(station, frame),
        }
        print(f"fetch-era5: {spec.station_id} {frame.height} rows")
    manifest = {
        "source": ARCHIVE,
        "licence": LICENCE,
        "retrieved_at": dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat(),
        "stations": entries,
    }
    (_REPO_ROOT / MANIFEST).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return 0


def verify() -> int:
    manifest = json.loads((_REPO_ROOT / MANIFEST).read_text(encoding="utf-8"))
    bad = [
        station
        for station, entry in manifest["stations"].items()
        if not (_REPO_ROOT / entry["path"]).exists()
        or _sha256(_REPO_ROOT / entry["path"]) != entry["sha256"]
    ]
    if bad:
        print(f"fetch-era5: missing or changed: {', '.join(bad)} - run 'make data-era5'")
        return 1
    print(f"fetch-era5: {len(manifest['stations'])} reference file(s) match the manifest")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Vendor ERA5 pressure (ADR-0088).")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    return verify() if args.verify else fetch()


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run the tests** → PASS (4 passed).

- [ ] **Step 5: Wire make and git.** In `Makefile`, after the `data:` target:

```make
data-era5:  ## ADR-0088 - fetch and vendor ERA5 pressure at each station (development time only)
	$(UV) run python scripts/fetch_era5.py
```

Append `	$(UV) run python scripts/fetch_era5.py --verify` as the last recipe line of `data-verify`,
add `data-era5` to `.PHONY`, and add `data/era5/` to `.gitignore` under `data/isd/` with the
comment `# ERA5 references (ADR-0088). Reproducible from data/ERA5_MANIFEST.json, which is committed.`

- [ ] **Step 6: Fetch** — `make data-era5` → exit 0, nine lines. Then `make data-verify` → exit 0.
Read `data/ERA5_MANIFEST.json`: every `median_hpa` should be small beside `robust_spread_hpa`
(a large median means a timezone or coordinate problem — stop and diagnose); note any station
with a large `near_identical_fraction`.

- [ ] **Step 7: Document** — add to `docs/DATASET_CARD.md` a section "ERA5 reference (source 3)":
the endpoint and parameters from ADR-0088 §1, the licence line, "fetched at development time
only", and that each station's `agreement` block is in the manifest (no numbers copied).

- [ ] **Step 8: Commit** — `feat: ERA5 pressure references fetched, vendored and checksummed (ADR-0088)`
(`scripts/fetch_era5.py`, the test, `Makefile`, `.gitignore`, `data/ERA5_MANIFEST.json`,
`docs/DATASET_CARD.md`).

---

### Task 3: The reference column — joined by time, excluded from every model

**Files:**
- Create: `backend/app/engine/features/reference.py`
- Modify: `backend/app/engine/features/__init__.py` (export; `feature_columns` excludes references)
- Modify: `backend/app/engine/root_cause_model.py` (`_EXCLUDED` includes references)
- Modify: `scripts/bench_channels.py` (`features_for` attaches the reference)
- Test: `backend/tests/unit/test_features_reference.py`

**Interfaces:**
- Produces: `REFERENCE_COLUMN = "era5_pressure_msl"`, `REFERENCE_COLUMNS: tuple[str, ...]`,
  `with_reanalysis(frame: pl.DataFrame, reference: pl.DataFrame | None) -> pl.DataFrame`
  (same rows, same order, plus `era5_pressure_msl`, null where absent);
  `bench_channels.REFERENCE_DIR = Path("data/era5")`;
  `bench_channels.reference_for(station_id: str) -> pl.DataFrame` (raises `FileNotFoundError`
  naming `make data-era5`).

- [ ] **Step 1: Write the failing tests** — `backend/tests/unit/test_features_reference.py`:

```python
"""ADR-0088 §3: the reference joins by time, keeps every row, and is never a model feature."""

from __future__ import annotations

import datetime as dt

import polars as pl

from app.engine.features import REFERENCE_COLUMN, feature_columns, with_reanalysis
from app.engine.root_cause_model import model_columns

UTC = dt.UTC
T = [dt.datetime(2024, 1, 1, h, tzinfo=UTC) for h in range(4)]


def _frame() -> pl.DataFrame:
    return pl.DataFrame(
        {"station_id": ["AWS-001"] * 4, "time": T, "pressure": [1010.0, None, 1012.0, 1013.0]}
    )


def test_the_reference_joins_by_time_and_keeps_rows_and_order() -> None:
    reference = pl.DataFrame({"time": [T[3], T[0]], REFERENCE_COLUMN: [1013.5, 1009.5]})

    joined = with_reanalysis(_frame(), reference)

    assert joined["time"].to_list() == T
    assert joined[REFERENCE_COLUMN].to_list() == [1009.5, None, None, 1013.5]
    assert joined["pressure"].to_list() == [1010.0, None, 1012.0, 1013.0]


def test_no_reference_is_a_null_column_not_an_error() -> None:
    joined = with_reanalysis(_frame(), None)

    assert joined[REFERENCE_COLUMN].null_count() == 4


def test_the_reference_is_not_a_model_feature() -> None:
    joined = with_reanalysis(_frame(), None)

    assert REFERENCE_COLUMN not in feature_columns(joined)
    assert REFERENCE_COLUMN not in model_columns(joined)
```

- [ ] **Step 2: Run** — `uv run pytest backend/tests/unit/test_features_reference.py -q` → FAIL (import error).

- [ ] **Step 3: Implement** `backend/app/engine/features/reference.py`:

```python
"""External reference columns (ADR-0088): joined by time, never a model feature.

A reference describes the atmosphere, not the instrument. Channel F reads it; no
model may, or Isolation Forest and the stage-2 root-cause model would change
under channels that are supposed to be untouched.
"""

from __future__ import annotations

import polars as pl

REFERENCE_COLUMN = "era5_pressure_msl"
REFERENCE_COLUMNS: tuple[str, ...] = (REFERENCE_COLUMN,)


def with_reanalysis(frame: pl.DataFrame, reference: pl.DataFrame | None) -> pl.DataFrame:
    """`frame` with `era5_pressure_msl` left-joined on `time`; same rows, same order."""
    if reference is None:
        return frame.with_columns(pl.lit(None, dtype=pl.Float64).alias(REFERENCE_COLUMN))
    column = reference.select("time", pl.col(REFERENCE_COLUMN).cast(pl.Float64))
    return frame.join(column, on="time", how="left", maintain_order="left")
```

In `features/__init__.py`: import and add `REFERENCE_COLUMN`, `REFERENCE_COLUMNS`,
`with_reanalysis` to `__all__`, and change `feature_columns`' body to
`return [c for c in frame.columns if c not in IDENTITY_COLUMNS and c not in REFERENCE_COLUMNS]`
(docstring: "…except `IDENTITY_COLUMNS` and `REFERENCE_COLUMNS` (ADR-0088)").
In `root_cause_model.py`: `_EXCLUDED = frozenset({"station_id", "time", *REFERENCE_COLUMNS})`.

- [ ] **Step 4: Run** → PASS (3 passed).

- [ ] **Step 5: Attach it in the benchmark path.** In `scripts/bench_channels.py` add:

```python
#: ADR-0088: ERA5 references, vendored by `make data-era5`.
REFERENCE_DIR = Path("data/era5")


def reference_for(station_id: str) -> pl.DataFrame:
    path = REFERENCE_DIR / f"{station_id}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"no ERA5 reference at {path}; run 'make data-era5'")
    return pl.read_parquet(path)
```

and change `features_for`'s return to:

```python
    observations = on_regular_hourly_grid(pl.read_parquet(parquet))
    station = observations["station_id"].drop_nulls()[0]
    return with_reanalysis(build_features(observations), reference_for(station))
```

(import `with_reanalysis` from `app.engine.features`). If any existing test calls `features_for`
on a synthetic station, give that test a reference file in its `tmp_path` and point
`bench_channels.REFERENCE_DIR` at it with `monkeypatch.setattr` — run
`uv run pytest backend/tests/unit/test_bench_channels.py backend/tests/unit/test_bench_holdout.py backend/tests/integration/test_training_runner.py -q`
and fix exactly the tests that fail with the `make data-era5` message.

- [ ] **Step 6: Commit** — `feat: the ERA5 reference joins the feature frame and no model reads it`.

---

### Task 4: Channel F, with the fixed-weight variant held at five channels

**Files:**
- Modify: `backend/app/schemas/common.py` (`EvidenceChannel.REANALYSIS = "reanalysis"`; docstring "six")
- Create: `backend/app/engine/channels/reanalysis.py`
- Modify: `backend/app/engine/channels/__init__.py` (export `ReanalysisChannel`)
- Modify: `backend/app/engine/fusion.py` (`FIXED_CHANNELS`)
- Modify: `scripts/bench_channels.py` (registry entry), `scripts/bench_ablation.py`,
  `scripts/bench_calibration.py`, `scripts/bench_guard.py`, `scripts/bench_holdout.py`,
  `scripts/bench_isd.py` (fixed paths use `FIXED_CHANNELS`)
- Test: `backend/tests/unit/channels/test_reanalysis.py`, `backend/tests/unit/test_fixed_channels.py`

**Interfaces:**
- Consumes: `REFERENCE_COLUMN`; `saturate(values, *, scale)`; `ChannelOutput(channel, score, evidence)`.
- Produces: `ReanalysisChannel()` with `.channel == EvidenceChannel.REANALYSIS`, `.fit(clean)`,
  `.score(frame) -> ChannelOutput` with evidence key `reanalysis_offset_hpa`;
  `fusion.FIXED_CHANNELS: tuple[EvidenceChannel, ...] = tuple(FIXED_WEIGHTS)`.

- [ ] **Step 1: Write the failing channel tests** — `backend/tests/unit/channels/test_reanalysis.py`:

```python
"""ADR-0088 §2: Channel F sees a pressure step against ERA5, and is silent without one."""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl
import pytest

from app.engine.channels.reanalysis import ReanalysisChannel
from app.engine.features import REFERENCE_COLUMN
from app.schemas.common import EvidenceChannel

UTC = dt.UTC
HOURS = 24 * 60


def _frame(offset_from: int | None = None, offset: float = 0.0, seed: int = 7) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    era5 = 1010.0 + 3.0 * np.sin(np.arange(HOURS) * 2 * np.pi / 12)
    pressure = era5 + 0.4 + rng.normal(0.0, 0.8, HOURS)
    if offset_from is not None:
        pressure[offset_from:] += offset
    start = dt.datetime(2024, 1, 1, tzinfo=UTC)
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * HOURS,
            "time": [start + dt.timedelta(hours=h) for h in range(HOURS)],
            "pressure": pressure,
            REFERENCE_COLUMN: era5,
        }
    )


def _fitted() -> ReanalysisChannel:
    channel = ReanalysisChannel()
    channel.fit(_frame())
    return channel


def test_it_names_itself_in_the_contract_vocabulary() -> None:
    assert ReanalysisChannel().channel is EvidenceChannel.REANALYSIS


def test_a_step_offset_raises_the_score_past_the_clean_edge_within_a_day() -> None:
    output = _fitted().score(_frame(offset_from=HOURS // 2, offset=4.0, seed=8))
    before = output.score[HOURS // 2 - 48 : HOURS // 2].max()
    after = output.score[HOURS // 2 + 24 :].min()

    assert before < 0.5 < after


def test_the_evidence_is_the_signed_offset_in_hpa() -> None:
    output = _fitted().score(_frame(offset_from=HOURS // 2, offset=4.0, seed=8))

    assert output.evidence["reanalysis_offset_hpa"][-1] == pytest.approx(4.0, abs=0.8)


def test_without_a_reference_it_is_silent_not_zero() -> None:
    frame = _frame().with_columns(pl.lit(None, dtype=pl.Float64).alias(REFERENCE_COLUMN))

    assert _fitted().score(frame).score.null_count() == HOURS


def test_a_score_depends_only_on_the_past() -> None:
    frame = _frame(seed=9)
    changed = frame.with_columns(
        pl.when(pl.int_range(HOURS) > 1000)
        .then(pl.col("pressure") + 50)
        .otherwise(pl.col("pressure"))
    )
    channel = _fitted()

    assert (
        channel.score(frame).score[:1001].to_list() == channel.score(changed).score[:1001].to_list()
    )


def test_scoring_before_fitting_is_an_error() -> None:
    with pytest.raises(RuntimeError, match="fit"):
        ReanalysisChannel().score(_frame())
```

- [ ] **Step 2: Write the failing fixed-variant test** — `backend/tests/unit/test_fixed_channels.py`:

```python
"""ADR-0088 §3: the fixed-weight variant is the five-channel baseline, everywhere."""

from __future__ import annotations

import re
from pathlib import Path

from app.engine.fusion import FIXED_CHANNELS, FIXED_WEIGHTS
from app.schemas.common import EvidenceChannel

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"


def test_the_fixed_variant_has_exactly_the_blueprint_five() -> None:
    assert FIXED_CHANNELS == tuple(FIXED_WEIGHTS)
    assert EvidenceChannel.REANALYSIS not in FIXED_CHANNELS
    assert len(FIXED_CHANNELS) == 5


def test_no_script_hands_the_fixed_variant_every_channel() -> None:
    offenders = [
        f"{path.name}:{number}"
        for path in sorted(SCRIPTS.glob("bench_*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if re.search(r"fixed_weight_fusion\([^)]*ALL_CHANNELS", line)
    ]
    assert offenders == []
```

- [ ] **Step 3: Run both** → FAIL (import errors).

- [ ] **Step 4: Implement.** In `schemas/common.py` add `REANALYSIS = "reanalysis"` after
`PERSISTENCE` and make the docstring "The six fusion channels, `s_A`..`s_F` (§11.1, §15.1;
F by ADR-0088)". In `fusion.py` add below `FIXED_WEIGHTS`:

```python
#: The fixed variant's channels: §11.1's blueprint five. Channel F (ADR-0088) is fused only by
#: the learned variant -- a sixth blueprint weight would be a judgement with nothing behind it.
FIXED_CHANNELS: tuple[EvidenceChannel, ...] = tuple(FIXED_WEIGHTS)
```

and add `"FIXED_CHANNELS"` to `__all__`. Create `backend/app/engine/channels/reanalysis.py`:

```python
"""Channel F -- pressure against ERA5 reanalysis (§10.6, ADR-0088).

An isolated calibration offset keeps the daily shape, the variable's own dynamics and its
coherence with the other two, so nothing inside one station's record sees it (ADR-0085).
An independent estimate of the same atmosphere does: ERA5 mean-sea-level pressure at the
station's coordinates. The station's own bias against it is learned per UTC hour on the
clean record; what remains, smoothed over a trailing day, is the offset.
"""

from __future__ import annotations

import polars as pl

from app.engine.channels.base import ChannelOutput, saturate
from app.engine.features import REFERENCE_COLUMN
from app.schemas.common import EvidenceChannel

__all__ = ["ReanalysisChannel"]

WINDOW_HOURS = 24
MIN_WINDOW_SAMPLES = 12
BIAS_MIN_SAMPLES_PER_HOUR = 30
SCALE_QUANTILE = 0.999


class ReanalysisChannel:
    """Fitted per station on its clean record; scores the de-biased trailing-day offset."""

    def __init__(self) -> None:
        self._bias: dict[int, float] | None = None
        self._fallback = 0.0
        self._scale = 0.0

    @property
    def channel(self) -> EvidenceChannel:
        return EvidenceChannel.REANALYSIS

    def fit(self, clean: pl.DataFrame) -> None:
        difference = _difference(clean)
        overall = difference.select(pl.col("d").median()).item()
        self._fallback = 0.0 if overall is None else float(overall)
        by_hour = (
            difference.drop_nulls("d")
            .group_by("hour")
            .agg(pl.col("d").median().alias("b"), pl.len().alias("n"))
        )
        self._bias = {
            int(row["hour"]): float(row["b"])
            for row in by_hour.iter_rows(named=True)
            if row["n"] >= BIAS_MIN_SAMPLES_PER_HOUR
        }
        offset = self._offset(clean).abs().drop_nulls()
        quantile = offset.quantile(SCALE_QUANTILE) if offset.len() else None
        self._scale = 0.0 if quantile is None else float(quantile)

    def score(self, frame: pl.DataFrame) -> ChannelOutput:
        if self._bias is None:
            raise RuntimeError("ReanalysisChannel must be fit on a clean record before scoring")
        offset = self._offset(frame)
        return ChannelOutput(
            channel=self.channel,
            score=saturate(offset.abs(), scale=self._scale).alias("s_F"),
            evidence={"reanalysis_offset_hpa": offset.alias("reanalysis_offset_hpa")},
        )

    def _offset(self, frame: pl.DataFrame) -> pl.Series:
        bias = self._bias or {}
        residual = _difference(frame).select(
            (
                pl.col("d")
                - pl.col("hour").replace_strict(
                    bias, default=self._fallback, return_dtype=pl.Float64
                )
            ).alias("r")
        )
        return residual.select(
            pl.col("r")
            .rolling_median(window_size=WINDOW_HOURS, min_samples=MIN_WINDOW_SAMPLES)
            .alias("m")
        )["m"]


def _difference(frame: pl.DataFrame) -> pl.DataFrame:
    missing = [c for c in ("time", "pressure", REFERENCE_COLUMN) if c not in frame.columns]
    if missing:
        raise ValueError(f"ReanalysisChannel needs columns {missing}; see with_reanalysis")
    return frame.select(
        (pl.col("pressure") - pl.col(REFERENCE_COLUMN)).alias("d"),
        pl.col("time").dt.hour().alias("hour"),
    )
```

Export it from `channels/__init__.py`. In `scripts/bench_channels.py` append to `CHANNELS`:

```
    ChannelSpec(
        name="reanalysis",
        label="Channel F - pressure against ERA5 reanalysis, de-biased trailing day (10.6)",
        factory=ReanalysisChannel,
    ),
```

In each of `bench_ablation.py`, `bench_calibration.py`, `bench_guard.py`, `bench_holdout.py`,
`bench_isd.py`: import `FIXED_CHANNELS` from `app.engine.fusion` and replace `ALL_CHANNELS`
with `FIXED_CHANNELS` **inside every `fixed_weight_fusion(...)` call** (lines listed by
`grep -n "fixed_weight_fusion(" scripts/bench_*.py`). In `bench_ablation.py` the fixed
variant's configurations must be built over `FIXED_CHANNELS` (the reference and one `minus_`
per fixed channel) and the learned variant's over `ALL_CHANNELS`: split the tuple that holds
`Configuration(REFERENCE, ALL_CHANNELS)` into `FIXED_CONFIGURATIONS` and
`LEARNED_CONFIGURATIONS` built by the existing `_without`, and have the fixed branch iterate the
first and the learned branch the second.

- [ ] **Step 5: Run** — the two new test files → PASS; then the whole fast suite
`uv run pytest backend/tests/unit -q -x` → PASS. A test that enumerates the five channels by
count (`len(EvidenceChannel) == 5` or a five-key dict) is updated to six only where the thing it
pins is the enum itself; a test pinning the **fixed** variant keeps five.

- [ ] **Step 6: Commit** — `feat: Channel F scores pressure against ERA5; the fixed baseline stays five channels`.

---

### Task 5: The sixth channel in the contract, the client, the label and the narrative

**Files:**
- Modify: `backend/app/schemas/inference.py` (`EvidenceScores.reanalysis`)
- Modify: `backend/tests/integration/api/canonical_fixtures.py`, `backend/app/api/v1/fixtures.py`
- Modify: `contracts/openapi.json` (regenerated), `frontend/src/lib/api/generated.ts` (regenerated)
- Modify: `frontend/src/lib/format/labels.ts` (`CHANNEL_LABEL.reanalysis`)
- Modify: `backend/app/engine/narrative.py` (a reanalysis clause)
- Test: `backend/tests/unit/test_narrative.py` (one new test)

**Interfaces:**
- Consumes: evidence key `reanalysis_offset_hpa` (Task 4).
- Produces: `EvidenceScores.reanalysis: float` in `[0, 1]`; the narrative clause
  "pressure has sat {m:+.1f} hPa from the ERA5 reanalysis over the past day".

- [ ] **Step 1: Write the failing narrative test** (append to `backend/tests/unit/test_narrative.py`,
building `NarrativeEvidence` the way that file's existing tests do, with
`contributions={EvidenceChannel.REANALYSIS: 0.6}` plus the other five at `0.08` each and
`channel_evidence={"reanalysis_offset_hpa": 3.2}`), asserting the narrative contains
`"+3.2 hPa from the ERA5 reanalysis"`.

- [ ] **Step 2: Run it** → FAIL.

- [ ] **Step 3: Implement the clause** in `narrative.py` beside `_coherence_clause`, used when
F is the leading channel (wire it where the other per-channel clauses are chosen):

```python
def _reanalysis_clause(evidence: NarrativeEvidence) -> str | None:
    """ADR-0088: a sustained gap from ERA5 is the offset, stated in the unit it was measured in."""
    offset = evidence.channel_evidence.get("reanalysis_offset_hpa")
    if offset is None:
        return None
    return f"pressure has sat {offset:+.1f} hPa from the ERA5 reanalysis over the past day"
```

Add `reanalysis: float = Field(ge=0.0, le=1.0)` to `EvidenceScores` (docstring "six channel
scores"). In both fixture files add `"reanalysis": 0.0` after every `"persistence": …` evidence
entry (`grep -n '"persistence"' backend/tests/integration/api/canonical_fixtures.py backend/app/api/v1/fixtures.py`).
Regenerate: `make contract`, then `cd frontend && npm run gen:api`. Add
`reanalysis: "ERA5 reanalysis",` to `CHANNEL_LABEL` (TypeScript refuses to build until it exists).

- [ ] **Step 4: Verify** — `uv run pytest backend/tests/unit/test_narrative.py backend/tests/integration/api -q`
→ PASS; `make contract-verify frontend-contract-verify` → exit 0; `cd frontend && npx tsc --noEmit && npx vitest run` → exit 0.

- [ ] **Step 5: Commit** — `feat: the contract carries Channel F - additive EvidenceScores field, client, label, narrative`.

---

### Task 6: Serving carries the reference

**Files:**
- Modify: `backend/app/services/registry.py` (`ModelBundle.references`)
- Modify: `backend/app/services/inference/scoring.py` (`detect` joins it)
- Modify: `scripts/train_bundle.py` (`references_for`, stored in the bundle)
- Test: `backend/tests/integration/test_inference_service.py` (two tests)

**Interfaces:**
- Produces: `ModelBundle.references: dict[str, pl.DataFrame]` (default `{}`), each with
  `time`, `era5_pressure_msl`; `train_bundle.references_for(stations: list[str]) -> dict[str, pl.DataFrame]`.

- [ ] **Step 1: Write the failing tests** in `test_inference_service.py`, using that file's
existing bundle fixture: (a) with `bundle.references[station]` set to a frame whose
`era5_pressure_msl` equals the window's pressure, `detect` returns detections whose
`evidence[EvidenceChannel.REANALYSIS]` is not `None` once 12 rows have passed; (b) with
`bundle.references = {}`, `detect` returns one detection per row, every
`evidence[EvidenceChannel.REANALYSIS]` is `None`, and nothing raises.

- [ ] **Step 2: Run** → FAIL.

- [ ] **Step 3: Implement.** In `ModelBundle` add, after `histories`:

```python
    #: ADR-0088: ERA5 pressure per station, joined by time at scoring. Absent -> Channel F is
    #: silent for that station, never an error: operations run past the vendored period.
    references: dict[str, pl.DataFrame] = field(default_factory=dict)
```

In `detect`, replace `features = build_features(observations, history=history)` with
`features = with_reanalysis(build_features(observations, history=history), bundle.references.get(station_id))`.
In `train_bundle.py` add `references_for(stations)` returning
`{s: bench_channels.reference_for(s) for s in stations}` and pass `references=references_for(stations)`
to `ModelBundle(...)`.

- [ ] **Step 4: Run** → PASS; `uv run pytest backend/tests/integration/test_training_runner.py -q` → PASS.

- [ ] **Step 5: Commit** — `feat: the bundle carries each station's ERA5 reference; serving joins it or stays silent`.

---

### Task 7: The pre-registered decision, and run history in the report

**Files:**
- Create: `backend/app/eval/preregistered.py`
- Modify: `scripts/bench_report.py` (an "Earlier complete runs" line)
- Test: `backend/tests/unit/test_preregistered.py`, `backend/tests/unit/test_bench_report.py`

**Interfaces:**
- Produces: `fisher_one_sided(hits_a: int, n_a: int, hits_b: int, n_b: int) -> float` (P that
  group a's hit count is at least observed under no difference);
  `era5_decision(current: dict, first_run: dict) -> dict` returning
  `{"detection": {band: {"p": float, "passes": bool}}, "chance": {"current": float, "first": float, "passes": bool}, "ships": bool}`;
  `bench_report.earlier_runs(results_dir: Path, current_sha: str) -> list[str]`.

- [ ] **Step 1: Write the failing tests** — `backend/tests/unit/test_preregistered.py`:

```python
"""ADR-0088 §4: the ship decision is computed, from counts, by the rule fixed in advance."""

from __future__ import annotations

import math

import pytest

from app.eval.preregistered import era5_decision, fisher_one_sided


def test_fisher_matches_a_hand_computed_tail() -> None:
    # 3 of 3 against 0 of 3: only the most extreme table, C(3,3)C(3,0)/C(6,3).
    assert fisher_one_sided(3, 3, 0, 3) == pytest.approx(1 / math.comb(6, 3))


def test_equal_counts_are_not_significant() -> None:
    assert fisher_one_sided(2, 27, 2, 27) > 0.5


def _events(variable: str, band: str, detected: int, chance: int, n: int = 27) -> list[dict]:
    return [
        {"variable": variable, "band": band, "delay": 1 if i < detected else None,
         "chance_hit": i < chance}
        for i in range(n)
    ]  # fmt: skip


def _run(pressure_detected: int, chance: int) -> dict:
    events = []
    for variable in ("temperature", "pressure", "humidity"):
        for band in ("mild", "moderate", "severe", "gross"):
            detected = pressure_detected if variable == "pressure" else 5
            events += _events(variable, band, detected, chance)
    return {"events": events}


def test_it_ships_when_pressure_clears_chance_without_new_false_alarms() -> None:
    decision = era5_decision(
        _run(pressure_detected=15, chance=2), _run(pressure_detected=2, chance=2)
    )

    assert decision["ships"] is True
    assert set(decision["detection"]) == {"moderate", "severe", "gross"}


def test_it_does_not_ship_when_chance_rises_past_the_bound() -> None:
    decision = era5_decision(
        _run(pressure_detected=15, chance=6), _run(pressure_detected=2, chance=2)
    )

    assert decision["chance"]["passes"] is False
    assert decision["ships"] is False
```

Append to `backend/tests/unit/test_bench_report.py`:

```python
def test_earlier_complete_runs_are_named(tmp_path: Path) -> None:
    for kind in bench_report.REQUIRED_KINDS:
        _write(tmp_path, "20260901T000000Z", kind, sha="old111")
        _write(tmp_path, "20260926T000000Z", kind, sha="new222")
    _write(tmp_path, "20260910T000000Z", "guard", sha="partial")

    assert bench_report.earlier_runs(tmp_path, "new222") == ["old111"]
```

- [ ] **Step 2: Run** → FAIL.

- [ ] **Step 3: Implement** `backend/app/eval/preregistered.py`:

```python
"""ADR-0088 §4, as code: the ERA5 channel's ship decision, from event counts."""

from __future__ import annotations

from math import comb
from typing import Any

REQUIRED_BANDS = ("moderate", "severe", "gross")
ALPHA = 0.05
CHANCE_MARGIN = 0.02


def fisher_one_sided(hits_a: int, n_a: int, hits_b: int, n_b: int) -> float:
    """P(A's hits >= observed) under the hypergeometric null of no difference."""
    total_hits, total = hits_a + hits_b, n_a + n_b
    upper = min(total_hits, n_a)
    tail = sum(
        comb(total_hits, k) * comb(total - total_hits, n_a - k) for k in range(hits_a, upper + 1)
    )
    return tail / comb(total, n_a)


def _pooled_chance(run: dict[str, Any]) -> float:
    events = run["events"]
    return sum(bool(e["chance_hit"]) for e in events) / len(events)


def era5_decision(current: dict[str, Any], first_run: dict[str, Any]) -> dict[str, Any]:
    detection = {}
    for band in REQUIRED_BANDS:
        cell = [e for e in current["events"] if e["variable"] == "pressure" and e["band"] == band]
        detected = sum(e["delay"] is not None for e in cell)
        chance = sum(bool(e["chance_hit"]) for e in cell)
        p = fisher_one_sided(detected, len(cell), chance, len(cell))
        detection[band] = {"p": p, "passes": p < ALPHA}
    now, first = _pooled_chance(current), _pooled_chance(first_run)
    chance_block = {"current": now, "first": first, "passes": now <= first + CHANCE_MARGIN}
    ships = all(d["passes"] for d in detection.values()) and chance_block["passes"]
    return {"detection": detection, "chance": chance_block, "ships": ships}
```

In `scripts/bench_report.py` add:

```python
def earlier_runs(results_dir: Path, current_sha: str) -> list[str]:
    """Other commits for which every required kind has a results file, oldest first."""
    kinds_by_sha: dict[str, set[str]] = {}
    first_seen: dict[str, str] = {}
    for path in sorted(results_dir.glob("*.json")):
        match = _FILENAME.match(path.name)
        if match is None or match["kind"] not in REQUIRED_KINDS:
            continue
        sha = str(json.loads(path.read_text(encoding="utf-8")).get("git_sha"))
        kinds_by_sha.setdefault(sha, set()).add(match["kind"])
        first_seen.setdefault(sha, match["stamp"])
    complete = [s for s, k in kinds_by_sha.items() if k >= set(REQUIRED_KINDS) and s != current_sha]
    return sorted(complete, key=first_seen.__getitem__)
```

Give `render` a keyword parameter `earlier: Sequence[str] = ()`; when non-empty, append after the
header the paragraph `"Earlier complete runs, kept in benchmarks/results/ and in git: "` followed
by the SHAs in backticks, comma-separated. In `main`, compute
`earlier_runs(Path(args.results), require_one_commit(results))` and pass it to `render`.

- [ ] **Step 4: Run** → PASS; `uv run mypy backend/app/eval` → exit 0.

- [ ] **Step 5: Commit** — `feat: the ERA5 ship decision is computed by ADR-0088's rule; the report names earlier runs`.

---

### Task 8: The second run, the decision, the findings

**Files:**
- Produces: `benchmarks/results/*` (ten new files), `docs/BENCHMARKS.md`, `docs/figures/*`,
  `benchmarks/results/<stamp>-era5_decision.json`, `models/current/*` (if shipped)
- Modify: `docs/DECISIONS.md` (ADR-0089 — findings), `docs/STATE.md`, `README.md` (Limitations)

- [ ] **Step 1: Clean tree, seals, run** — `git status --porcelain` empty; then, in the
background, `make bench-all > "$TEMP/run2.log" 2>&1; echo "exit=$?" >> "$TEMP/run2.log"`
(about 75 minutes). Expected exit 0. A failure is a defect: diagnose with
superpowers:systematic-debugging before re-running anything.

- [ ] **Step 2: Decide** — run and save the decision:

```bash
uv run python -c "
import json, glob, pathlib, datetime as dt, sys; sys.path.insert(0, 'backend')
from app.eval.preregistered import era5_decision
files = sorted(glob.glob('benchmarks/results/*-isolated_offsets.json'))
current = json.load(open(files[-1])); first = json.load(open('benchmarks/results/20260925T175200Z-isolated_offsets.json'))
decision = era5_decision(current, first) | {'current_file': files[-1], 'git_sha': current['git_sha']}
stamp = dt.datetime.now(dt.UTC).strftime('%Y%m%dT%H%M%SZ')
pathlib.Path(f'benchmarks/results/{stamp}-era5_decision.json').write_text(json.dumps(decision, indent=2) + '\n', encoding='utf-8', newline='\n')
print(decision['ships'])"
```

- [ ] **Step 3: Verify the untouched channels are untouched** — for every fixed-variant row in
the new ablation, guard and calibration results, the numbers equal the first run's
(`20260925T172811Z-ablation.json`, `20260925T173050Z-guard.json`, `20260925T173322Z-calibration.json`)
exactly; and the `statistical`, `coherence`, `persistence`, `isolation`, `temporal` rows of the new
channels file equal `20260925T172507Z-channels.json`'s. Any difference means the reference leaked
into a model: stop and diagnose.

- [ ] **Step 4a (ships):** `make faultlab-verify` and `check_number_provenance.py` → exit 0.
Append **ADR-0089 — findings** (words only, per ADR-0085's form: what the decision file says,
per band; what moved in the learned rows; that the fixed rows reproduced). Update README's first
limitation: pressure offsets are now detected against ERA5 from the moderate band up, in words,
and only within ERA5's publication lag in operations; temperature remains. Commit the ten
results, the decision file, `BENCHMARKS.md`, figures, and `models/current/*` (ADR-0086 §1: the
retrain is committed with this ADR) — `feat: Channel F ships - the second benchmark run and ADR-0089`.

- [ ] **Step 4b (does not ship):** Append ADR-0089 stating which criterion failed. Remove the
`reanalysis` entry from `bench_channels.CHANNELS` (the class, its tests, the contract field and
the reference plumbing stay: §10.6's "documented, tested, unenabled path"), then
`git checkout -- models/current` so the served bundle stays the measured five-channel one.
Commit the decision file and ADR only — `docs: Channel F does not ship - ADR-0089`. The first
run's `BENCHMARKS.md` stands.

- [ ] **Step 5 (ships only): the clean-clone gate** exactly as ADR-0086 §6 (fresh clone,
`docker compose up --build --wait`, readiness true, then the offline override) → exit 0.

---

### Task 9 (human): the clean-data false-alarm audit, if F shipped

- [ ] Redo §14.4's audit on the new `audit_sample` block in the newest
`benchmarks/results/*-isd.json`, as on 2026-09-14; record the outcome in `docs/STATE.md` beside
open item 13, and tick the ledger.
