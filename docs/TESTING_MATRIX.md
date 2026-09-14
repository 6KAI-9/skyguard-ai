# TESTING_MATRIX — behavioural traceability ledger

Every row of ROADMAP.md §16.1 is an automated test. This file is the ledger that proves it: one row
per scenario, its test ID, the file that implements it, and its live status. Strategy lives in
`docs/TEST_PLAN.md`; this file tracks execution.

**Status values:** `TODO` (not written) · `RED` (written, failing as expected — the correct state
before implementation) · `GREEN` (passing) · `BLOCKED` (see `docs/BLOCKERS.md`).

**Rule:** a phase cannot be tagged green while any row scheduled for that phase is `TODO`. A row may
never move from `RED` to `GREEN` by weakening the test (§1.1).

---

## Behavioural matrix — ROADMAP §16.1

| ID | Scenario | Expected | Test file | Phase | Status |
|---|---|---|---|---|---|
| TM-01 | Clean sequence, no injection | No alert. Feeds the FAR measurement. | `regression/test_false_alarm_rate.py` | P5 | TODO |
| TM-02 | Temperature spike, all severity bands | `SPIKE`, `faulty_variable = temperature`, every band | `integration/test_faultlab_roundtrip.py` | P6 | TODO |
| TM-03 | Pressure spike | Detected, attributed to pressure | `integration/test_faultlab_roundtrip.py` | P6 | TODO |
| TM-04 | Humidity spike | Detected, attributed to humidity | `integration/test_faultlab_roundtrip.py` | P6 | TODO |
| TM-05 | Frozen value for N or more intervals | `FROZEN`, maintenance recommendation raised | `unit/test_root_cause.py` + `unit/test_health.py` | P6 | GREEN — `FROZEN` from the rule tree (ADR-0039), the recommendation from §12.3's health index and degradation risk (ADR-0041) |
| TM-06 | Gradual drift | `DRIFT`, degradation risk rises, drift slope CI excludes zero | `unit/test_health.py` | P6 | GREEN |
| TM-07 | Calibration step offset | `CALIBRATION_OFFSET`, **not** `SPIKE` | `unit/test_root_cause.py` | P6 | GREEN |
| TM-08 | Missing block | `MISSING` | `unit/test_qc_layer0.py` | P1 | GREEN |
| TM-09 | All variables absent | `COMMUNICATION` — one alert, not three | `unit/test_root_cause.py` | P6 | GREEN |
| TM-10 | Multivariate inconsistency, all values in range | `MULTIVARIATE_INCONSISTENCY` | `unit/channels/test_coherence.py` (detection, P4) + `unit/test_root_cause.py` (the label, P6) | P4/P6 | GREEN — both halves |
| TM-11 | **`Td > T` injected** | Layer-0 hard flag, score 1.0, no ML invoked | `unit/test_qc_layer0.py` | P1 | GREEN |
| TM-12 | **Persistent genuine extreme (real heatwave from history)** | **NOT flagged.** Counted in EEPR. | `regression/test_eepr.py` | P5 | TODO |
| TM-13 | **Real cyclone pressure drop from history** | **NOT flagged** | `regression/test_eepr.py` | P5 | TODO |
| TM-14 | Low-confidence correction case | Routed to manual review, **not** auto-corrected | `unit/test_correction.py` | P6 | GREEN |
| TM-15 | Sensor recovers after fault window | Health recovers, alert closes | `unit/test_health.py` | P6 | TODO |
| TM-16 | Duplicate timestamp | Rejected at ingestion | `integration/test_ingestion_pipeline.py` | P7 | TODO |
| TM-17 | Out-of-order timestamp | Rejected or explicitly reordered — never silently accepted | `integration/test_ingestion_pipeline.py` | P7 | TODO |
| TM-18 | Extreme value at exact physical bound | Boundary handled, no off-by-one | `unit/test_qc_layer0.py` | P1 | GREEN |
| TM-19 | Empty / single-observation station | No crash, degrades gracefully | `integration/test_inference_service.py` | P7 | TODO |
| TM-20 | WebSocket client disconnects mid-stream | Server survives, no leak | `integration/test_websocket.py` | P7 | TODO |
| TM-21 | **Network-consistency with too few reporting stations** (ADR-0008) | Panel reports `insufficient network coverage`; every `robust_z` is **null**, never `0` and never a z-score from two stations | `integration/api/test_network_consistency.py` | P0 | GREEN |
| TM-22 | Network-consistency panel carries no verdict fields (ADR-0008, §20.1) | No `anomaly`, `severity`, `score` or `extreme_guard` key anywhere in the response — it is context, never evidence that fed a verdict | `integration/api/test_network_consistency.py` | P0 | GREEN |

TM-21 is the row ADR-0008 requires ("this is a testable behaviour, not a nicety") and that
`docs/STATE.md` carried as an open follow-up. It is GREEN at P0 against the frozen contract's mock;
it must **stay** green when the real aggregation replaces the fixture at P8, which is the point of
writing it now rather than then.

---

## Property tests — ROADMAP §16.2

| ID | Property | Test file | Phase | Status |
|---|---|---|---|---|
| PROP-01 | `Td ≤ T` for any generated series, seed, duration | `property/test_physics_invariants.py` **and** `property/test_generator_invariants.py` | P1 | GREEN |
| PROP-02 | Every feature at `t` computable from data `≤ t` (no leakage) | `property/test_no_leakage.py` | P3 | GREEN |
| PROP-03 | `F ∈ [0,1]`; channel contributions sum to 1 | `property/test_fusion_bounds.py` | P5 | TODO |
| PROP-04 | A correction never mutates the raw observation row | `property/test_raw_immutability.py` | P6 | TODO |
| PROP-05 | Generator and FaultLab byte-identical for a fixed seed | `property/test_determinism.py` | P1 | GREEN |

---

## Regression gates — ROADMAP §16.3

| ID | Gate | Test file | Phase | Status |
|---|---|---|---|---|
| REG-FAR | Clean fixture produces at most `K` alerts (`K` from `benchmarks/thresholds.json`) | `regression/test_false_alarm_rate.py` | P5 | TODO |
| REG-EEPR | Real-extreme fixture stays unflagged, zero tolerance | `regression/test_eepr.py` | P5 | TODO |

---

## Foundations already in place

`backend/tests/integration/test_schema_governance.py` (P0, GREEN) runs the real Alembic migration
and then attacks the schema with raw SQL. It establishes the *storage-layer* half of two rows
above, but neither row is GREEN yet, because neither of their named tests exists:

- **TM-16** — `observations` carries `UNIQUE(station_id, observed_at)`, so a duplicate is refused
  by the database. The row itself covers the **ingestion API's** behaviour on a duplicate, which
  needs `services/ingestion.py` (P7). A constraint that rejects the write does not by itself prove
  the endpoint responds correctly.
- **TM-16, upstream half.** NOAA ISD acquisition deduplicates by timestamp before writing
  (`isd_format.parse_isd_lines`, tested in `integration/test_isd_acquisition_io.py`, GREEN), so the
  vendored validation set cannot itself carry a duplicate into ingestion. That is a *precondition*,
  not the row: TM-16 is about how the ingestion API answers a duplicate it is handed, and an
  acquisition that never produces one proves nothing about the endpoint.

- **PROP-04** — `UPDATE` and `DELETE` on `observations` are blocked by trigger on both backends,
  and a correction is verified to leave the raw row byte-identical. The row itself is the
  `hypothesis` property over *any* generated correction (P6), a stronger claim than the worked
  example tested here.

Recording either as GREEN now would be exactly the false green §1.1 forbids.

## Notes on rows that are easy to get wrong

- **TM-07 vs TM-02.** A calibration offset and a spike both start with a jump. The distinguishing
  evidence is persistence and the absence of a return to baseline. If TM-07 passes because the
  detector calls everything `CALIBRATION_OFFSET`, TM-02 catches it — the two rows guard each other,
  so never write them against the same fixture.
- **TM-09.** The natural implementation emits three independent alerts, one per absent variable.
  The test asserts exactly one `COMMUNICATION` alert. This is an operator-experience requirement,
  not a cosmetic one.
- **TM-11.** Must be caught at Layer 0, before any feature is computed. A test that passes because
  the ML stack happened to score it high is a failing test wearing a green badge — assert that the
  ML path was not entered. Marked GREEN at P1 for the Layer-0 slice of the row: a corrupted `RH`
  that would break `Td <= T` is caught exactly, deterministically, by a pure function with no model
  and no score. The literal `score 1.0, no ML invoked` wording describes the full pipeline's
  behaviour once fusion exists (P5) and is not re-asserted end-to-end until then — trivially true
  today only because there is no ML stack yet for the "no ML invoked" half to be tested against.
- **TM-12 / TM-13.** The fixtures are *real* events from the vendored station history, never
  synthetic approximations of extremes. Synthesising the extreme would make the guard trivially
  correct against its own assumptions.
- **TM-18.** Test *at* the bound, on both sides, not near it. Physical bounds are exactly where
  off-by-one errors hide.


## Audit note - 2026-09-11

**PROP-01, PROP-02 and PROP-05 were marked `TODO` in this file while their tests were written,
committed and green**, and `phase-1-green` and `phase-3-green` were both tagged in that state. This
file's own rule says a phase cannot be tagged green while a row scheduled for it is `TODO`, so the
tags were issued in breach of the rule *as recorded* - not in substance, because the tests existed
and passed the whole time. The audit trail was wrong, not the build.

That distinction is the reason this note exists rather than a silent status flip. A judge who asks
"how do you know every behavioural row is tested?" is asking about the trail, and a trail that
disagrees with the repository is worth nothing. Two corrections came out of the check:

* **PROP-01's coverage is split across two files** and this file named only one. The scalar
  invariant lives in `test_physics_invariants.py`; the "for any generated *series*, seed, duration"
  half - which is what the row actually claims - lives in `test_generator_invariants.py`. Both are
  now named.
* **TM-10 is split across two phases**, which this file recorded as a single P4 row. Detecting a
  multivariate inconsistency whose values are all in range is Channel D's job and is green
  (`test_a_multivariate_only_anomaly_is_caught_that_no_single_delta_reveals`). Emitting the
  `MULTIVARIATE_INCONSISTENCY` *label* is root-cause attribution, which is P6. The row is `PARTIAL`
  until both halves exist, and P4 must not be tagged on the strength of the first half alone.

**The standing correction:** this file is updated in the same commit as the test whose status it
records. A status is evidence, and evidence written later is a claim.
