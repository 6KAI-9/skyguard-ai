# Dataset card

ROADMAP §6.2. Hand-authored — unlike `docs/DATA_PROFILE.md` and `docs/ISD_PROFILE.md`, both
generated, which carry the exact per-station figures for the training set and the NOAA ISD
validation set respectively. This document does not restate those
numbers; it explains what the dataset is, where it comes from, and what it deliberately does
not include, so the two documents cannot drift apart. Regenerate the profile with
`make data-profile` after any change to either.

## Source

**Meteostat** (`pip install meteostat`, `>=2.1.4`) — source 1 of the ROADMAP §6.1 acquisition
ladder. A Python client over Meteostat's own blended hourly dataset, which merges several
upstream feeds (DWD MOSMIX, METAR, ISD, SYNOP, and others) into one gap-filled hourly series
per station. No API key.

**Licence:** Meteostat's bulk data is derived from NOAA, DWD, and other national met services
and is published under CC BY-NC 4.0 — **non-commercial use only**, which is what SIH's
non-commercial internal/national rounds are. Cite as: Meteostat (meteostat.net), derived in
part from NOAA NCEI and Deutscher Wetterdienst data.

**Access method:** `meteostat.hourly(station_id, start, end, parameters=[TEMP, RHUM, PRES])`.
The acquisition code is `scripts/data_acquisition.py`; run it with `make data`.

## Stations

Nine stations (§6.2 asks for 8–15). Selected to span the four named climate zones — coastal
humid, inland arid, high-altitude, monsoon-heavy — subject to the coverage constraint below.
Internal `AWS-###` identifiers per §6.5; external Meteostat identifiers and full metadata
(name, coordinates, elevation, climate-zone label) live in `scripts/data_acquisition.py`'s
`STATIONS` registry, which is the single source of truth for this table rather than a copy of
it — a test (`test_data_acquisition.py::TestStationRegistry`) holds the registry to the same
constraints this card describes (count, uniqueness, India bounding box, zone diversity).

| Internal ID | Station | Climate zone |
|---|---|---|
| AWS-001 | New Delhi / Palam | Continental plains |
| AWS-002 | Bombay / Santacruz | Coastal humid, monsoon |
| AWS-003 | Madras / Minambakkam | Coastal, tropical wet-dry |
| AWS-004 | Calcutta / Dum Dum | Humid subtropical, monsoon |
| AWS-005 | Bangalore / Hindustan Airport | Tropical plateau |
| AWS-006 | Nagpur Sonegaon | Central India, semi-arid |
| AWS-007 | Thiruvananthapuram | Equatorial coastal humid |
| AWS-008 | Srinagar | High-altitude, cold continental |
| AWS-009 | Ahmadabad | Arid western plains |

Every station was located by querying Meteostat's own station database against the target
city's known coordinates (`meteostat.stations.nearby`) and confirming the returned station's
name, elevation, and distance to the query point (`meteostat.stations.meta`) — not by typing a
WMO number from memory. All nine sit within roughly 7 km of their named city.

### Stations considered and excluded

Three additional candidates were researched to strengthen the arid and high-rainfall/high-
altitude representation: **Jodhpur** (Thar desert), **Shimla** (Himalayan hill station), and
**Guwahati** (Northeast India, extreme monsoon rainfall). None has real-observation hourly
coverage on Meteostat's blended network (`dwd_mosmix`) for a multi-year span — their only
option with multi-year hourly coverage was `metno_forecast`, which is **numerical model
output, not station observations**. Backfilling with it would misrepresent a "real vendored
dataset" as something it is not, given this project's whole premise is trust in genuine
station data. They are excluded rather than silently included with a different data character
than the other nine. Alternate arid/high-rainfall candidates (Jaisalmer, Bhuj, Shillong,
Cherrapunji) were also checked and have the same gap. Srinagar (1664 m) still gives the dataset
a genuine high-altitude station; Nagpur and Ahmedabad, while not true desert stations, are
semi-arid to arid and are the closest real-observation stand-ins available.

## Period and sampling

**2021-01-01 to 2024-12-31**, hourly — four full calendar years, chosen to start after
Meteostat's blended hourly pipeline had stabilised (coverage begins 2018-01-28; the first
~2.5 years were skipped as a ramp-up margin) and to end safely before this project's "today"
(`docs/STATE.md`). Four years span four monsoon cycles (roughly June–September each year) and
multiple winter cold spells and pre-monsoon heat spikes per station — see
`docs/DATA_PROFILE.md` for the actual measured extremes per station.

## Units and conventions (§6.5)

- **Temperature:** °C. **Pressure:** hPa, **mean sea level** —
  `app.schemas.common.PressureReference.MSL`. Confirmed two ways: Meteostat's own
  documentation states `pres` is MSL, and independently, the fetched values for Srinagar
  (1664 m elevation) sit in the same ~990–1040 hPa band as the sea-level stations rather than
  the ~840–880 hPa a station-level reading at that altitude would show — station-level and MSL
  differ by roughly 12 hPa per 100 m near sea level, so an MSL reading at 1664 m is the only
  explanation consistent with the numbers actually returned. **Relative humidity:** %,
  `0 < RH <= 100`.
- **Timestamps:** stored UTC, timezone-aware. Meteostat's own returned index is timezone
  **naive** (documented as UTC when the query's `timezone` argument is left at its default of
  `None`); `scripts/data_acquisition.py`'s `to_canonical_frame` explicitly localises it to UTC
  rather than passing a naive value through, per §6.5's standing rule.
- **Missing values:** preserved as nulls exactly as Meteostat reports them — never coerced into
  a sentinel. §10.1's own prose is explicit that a sentinel like `-999` poisons a rolling
  statistic; the boundary where that could happen silently is covered by
  `test_a_missing_reading_becomes_a_null_not_a_sentinel`.
- **Station identifiers:** internal `AWS-###` per §6.5; the Meteostat/WMO identifier is kept
  only in the acquisition registry, not used as the canonical key anywhere downstream.

## Validation source — NOAA ISD (§6.1 source 2)

A **second, separate dataset**, in `data/isd/`, acquired by `make data-isd`. It is not training
data and must not be merged into `data/raw/`: it is the independent yardstick §14.4 measures the
detector against, and a yardstick mixed into the training set stops being one. Per-station figures
are in `docs/ISD_PROFILE.md` (generated); the reasoning behind every choice below is ADR-0014.

**What it is:** NOAA's Integrated Surface Database — **full ISD, not ISD-Lite**. The distinction is
the whole point. ISD-Lite carries no quality flags; full ISD attaches a per-observation quality
code to air temperature, dew point, and sea-level pressure. Those codes are real judgements made by
an operational quality-control system about real observations, which is what §14.4 needs and what
synthetic FaultLab labels cannot supply.

**Licence:** US Government public domain. No key, no rate limit, direct HTTPS bulk download from
`https://www.ncei.noaa.gov/pub/data/noaa/<year>/<usaf>-<wban>-<year>.gz`.

**Stations:** the same nine as above, resolved to NOAA's `USAF`/`WBAN` pair against NOAA's own
`isd-history.csv` by coordinate, name, and elevation (ADR-0014 §5). The registry lives in
`scripts/isd_acquisition.py`'s `STATIONS`.

**Report type:** SYNOP (`FM-12`) only, giving a 3-hourly series. METAR (`FM-15`) records make up
the large majority of every file and carry **no sea-level pressure at all**, so they cannot exercise
a detector built on T/P/RH coherence (ADR-0014 §4).

**Derived humidity:** ISD has no relative-humidity element. RH is derived from the reported
temperature and dew point through the engine's own `physics.saturation_vapour_pressure`, so this
dataset and the engine cannot disagree about what saturation means. The measured dew point is kept
alongside it so the derivation stays auditable.

**Known gaps — these are real and are not worked around:**

- **AWS-008 (Srinagar) has effectively no ISD coverage.** NCEI holds no bulk file for it in 2021,
  2022 or 2023, and its 2024 file yields a handful of records with no pressure. Srinagar remains a
  full station in the Meteostat training set; it simply cannot contribute a real label.
- **AWS-005 (Bangalore) reports SYNOP without sea-level pressure.** Its temperature and dew-point
  flags are usable; its rows cannot exercise the pressure channel.
- **Every flag in this network is "suspect"; none is "erroneous."** §14.4 is therefore agreement
  against a conservative operational judgement, not against confirmed-bad ground truth — which is
  why §14.4 asks for a hand-audit of the disagreements rather than a single agreement rate.

**No synthetic fallback.** Unlike `make data`, a station that cannot be fetched here is reported
and left out. A generated series carries no NOAA flags, so falling back would manufacture a
"validation set" labelled by us and present it as external corroboration.

## Reference source — ERA5 via Open-Meteo (§6.1 source 3, ADR-0088)

Hourly ERA5 **mean-sea-level pressure** at each station's coordinates, from Open-Meteo's
archive API (`models=era5`, `hourly=pressure_msl`, `timezone=GMT`, no key), for the same
2021–2024 span as `data/raw/`. It is the reference Channel F compares station pressure against;
it is never an input to any other channel or model. Fetched once at development time by
`make data-era5` into `data/era5/` (gitignored) with `data/ERA5_MANIFEST.json` (committed);
the demo never fetches, because the served bundle carries the reference (ADR-0086).

**Licence:** ERA5 is Copernicus Climate Change Service data; Open-Meteo redistributes it under
CC BY 4.0. Cite Hersbach et al. (2020), *The ERA5 global reanalysis*, and open-meteo.com.

**Agreement with the station record** is recorded per station in the manifest's `agreement`
block — the median and robust spread of station minus ERA5, and the share of near-identical
rows. Read on 2026-09-26: the timezone is right at every station (shifting ERA5 by five or six
hours widens the spread everywhere); no station's pressure looks copied from a model; the
low-lying stations agree closely. The two elevated stations do not, for a known reason:
reducing a high station's pressure to sea level depends on temperature, so **AWS-005
(Bangalore)** carries a steady offset with a strong daily cycle, and **AWS-008 (Srinagar)** a
seasonal one. Channel F learns a bias per hour of day, which absorbs the first but not the
second, so Channel F is expected to be less sensitive at Srinagar.

## Known data-quality notes

The raw vendored files are stored exactly as acquired — append-only in spirit, never modified
after being written (ROADMAP §1.1: `data/raw/` must not be edited after sealing). That means a
small number of physically-suspect readings (for example, `RH = 0`, which §10.1 treats as
suspect rather than valid — see the Physical range row in §10.1's table) exist in the raw
files exactly as Meteostat returned them. This is intentional and expected: catching exactly
this kind of reading is Layer-0 QC's job at inference time (`app.engine.qc_layer0`), not
acquisition's. Vendoring already-cleaned data would remove the very defects the detector needs
to be tested against.

## Demo fixture

`data/demo/AWS-001-2024.parquet` — one station-year (New Delhi / Palam, 2024, 8784 hourly
rows), committed so the demo runs on a fresh clone with zero network (§6.3). A slice of the
already-vendored `data/raw/AWS-001.parquet`, not a separate fetch.

## Manifest

`data/MANIFEST.json` (committed) records, per station: relative path, SHA-256, row count,
source (`meteostat` or `synthetic-fallback` — §1.1's mandatory fallback when a live fetch
fails), and retrieval timestamp. `make data-verify` recomputes every checksum and fails on any
mismatch. `data/raw/` itself is gitignored — the manifest is the committed, reviewable record
of what it should contain.

`data/ISD_MANIFEST.json` (committed) does the same for `data/isd/`, with source `noaa-isd`.
`make data-verify` checks both manifests and fails on a mismatch in either.
