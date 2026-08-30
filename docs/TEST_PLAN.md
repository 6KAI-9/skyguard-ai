# TEST_PLAN — testing strategy, coverage targets, and gate design

**Authority:** `docs/ROADMAP.md` §16 (testing matrix), §14 (evaluation protocol), §1.1 (forbidden
actions). Where this file and ROADMAP.md disagree, ROADMAP.md wins and this file gets fixed.
Written at §0.3, before any scaffolding, so the harness shape is decided up front.

**Companion file:** `docs/TESTING_MATRIX.md` holds the row-by-row traceability table (behavioural
scenario → test ID → file → status). This file holds the strategy; that file holds the ledger.

---

## 1. Why the harness is designed before the code

This project's credibility rests on a claim that is easy to fake and hard to prove: *we keep real
extreme weather and reject sensor failure that mimics it.* A test suite bolted on afterwards
measures whatever the code happens to do. So the acceptance test comes first, always (ROADMAP §1),
and two of the suites below — the false-alarm and EEPR regression gates — exist specifically to
stop a "recall improvement" that is actually a regression into constant alarming.

---

## 2. Test taxonomy and layout

```
backend/tests/
├── unit/           small · single process · no I/O · milliseconds
│   ├── test_physics.py            # full coverage — floor in pyproject.toml
│   ├── test_qc_layer0.py
│   ├── test_features.py
│   ├── channels/                  # one file per channel A–E
│   ├── test_fusion.py
│   ├── test_extreme_guard.py
│   ├── test_root_cause.py
│   ├── test_explain.py
│   ├── test_health.py
│   ├── test_correction.py
│   └── test_units.py
├── property/       hypothesis · physics + leakage invariants (§16.2)
│   ├── test_physics_invariants.py
│   ├── test_no_leakage.py
│   ├── test_fusion_bounds.py
│   ├── test_raw_immutability.py
│   └── test_determinism.py
├── integration/    medium · localhost only · real SQLite, real engine
│   ├── api/                       # FastAPI TestClient + async session
│   ├── test_ingestion_pipeline.py
│   ├── test_inference_service.py
│   ├── test_faultlab_roundtrip.py
│   └── test_websocket.py
├── regression/     the two gates that guard against silent degradation
│   ├── test_false_alarm_rate.py
│   └── test_eepr.py
└── fixtures/       committed, deterministic, small
    ├── clean_station_year.parquet     # FAR fixture
    ├── real_extremes.parquet          # EEPR fixture (heatwave + cyclone)
    └── scenarios/                     # dev-suite YAML only; test/ is sealed
```

```
frontend/
├── src/**/*.test.ts(x)     Vitest · component + hook logic
└── e2e/                    Playwright · smoke only
    └── inject-fault.spec.ts   load dashboard → inject fault → assert alert + XAI panel
```

**Pyramid shape for this project:** most of the suite is unit + property, a thin band of
integration, a single E2E path. One Playwright test that injects a fault and asserts the alert
appears is worth twenty component tests (§7).

---

## 3. What is tested where

| Surface | Suite | Rule |
|---|---|---|
| `engine/physics.py` | unit + property | Pure functions, no dependencies. **Full coverage or the build fails.** Expected values hand-computed or from published constants — never copied from program output (§1.1). |
| `engine/qc_layer0.py` | unit | Bounds, missingness, heartbeat, monotonic time. Boundary values tested *at* the bound, not near it. |
| `engine/features.py` | property | Leakage is the risk, not arithmetic. Every feature at `t` computable from data `≤ t`. |
| `engine/channels/*` | unit + benchmark | Each channel scored individually against the dev suite before fusion exists (§17.2 P4 gate). |
| `engine/fusion.py`, `extreme_guard.py` | unit + property + regression | Bounds property (`F ∈ [0,1]`, contributions sum to 1) plus the two regression gates. |
| `engine/correction.py` | unit + integration | Governance invariant: the raw row is never mutated. Asserted at the DB layer, not just in the function. |
| `engine/simulator/generator.py` | property | Byte-identical output for a fixed seed, across runs and machines. |
| `faultlab/*` | integration | Injector → label → detector round trip. Labels are ground truth; a scenario that emits no label is a bug. |
| `api/v1/*` | integration | Real SQLite session, real engine. Contract tests assert the response matches the frozen OpenAPI schema. |
| `services/ingestion.py` | integration | Duplicate and out-of-order timestamps rejected at the boundary, never silently accepted. |
| Frontend components | Vitest | Rendering and hook logic against mocked API responses generated from the OpenAPI schema. |
| Full stack | Playwright | One smoke path. Runs against a live backend, not a mock. |

---

## 4. Determinism policy

Flaky tests destroy the value of a gate. Three rules:

1. **Every stochastic component takes an explicit seed** from `backend/app/core/seeds.py`. No test
   calls an unseeded RNG. `IsolationForest`, the generator, FaultLab injectors, and any train/val
   split all read their seed from config.
2. **No wall-clock dependence.** Tests inject a fixed `now`; timestamps are timezone-aware UTC.
   A test that passes in the morning and fails after midnight IST is a bug in the test.
3. **No test-order dependence.** Each test builds and tears down its own state. CI runs
   `pytest -p no:randomly -q` in the gate and `pytest -p randomly` nightly to catch order coupling.

---

## 5. Coverage targets and enforcement

| Target | Floor | Enforcement |
|---|---|---|
| `backend/app/engine/physics.py` | full <!-- threshold: ROADMAP §16.3 — physics.py is 100% or the build fails --> | dedicated `--cov-fail-under` invocation |
| `backend/app/engine/` | ROADMAP §16.3 engine floor | `pytest --cov=backend/app/engine --cov-fail-under=<engine floor>` |
| Everything else in `backend/` | ROADMAP §16.3 general floor | `--cov-fail-under=<general floor>` |
| Frontend | no line floor | gated on `npm run build` + the Playwright smoke path instead |

The numeric floors live in `pyproject.toml` under `[tool.coverage]`, which is the single place they
are written. This table points at them rather than restating them, so the two cannot drift and the
number-provenance check (§9) has nothing to trip over.

Coverage is a floor, not a goal. A heavily line-covered module with no property tests on its
invariants is worse than a less-covered one that has them. Coverage never substitutes for a row of
the behavioural matrix.

**Ratchet rule:** the floors may be raised, never lowered. Lowering a floor to make a build pass is
a §1.1 violation in spirit (narrowing a failing gate) and requires an ADR.

---

## 6. Gate design

Three levels, cheapest first, fail-fast at every level.

### 6.1 Task gate
Every task in `docs/STATE.md` names one exact command. Exit code 0 or the task is not done. The
command and its exit code must appear in the session transcript before the checkbox is ticked.

### 6.2 Phase gate
The command in ROADMAP §17.2's exit-gate column. On exit 0:
`git tag -a phase-N-green -m "<gate command> exit 0"`.

### 6.3 Full gate — `make ci`
Ordered so the fastest, most-likely-to-fail check runs first and the slow Docker build runs last:

```
ruff check                      # lint
ruff format --check             # formatting
mypy backend/app/engine         # strict types, engine only
pytest -q                       # unit + property + integration + regression
npm run lint
npm run build                   # catches TS errors the linter misses
docker compose build            # last, because it is slowest
```

Every gate command lives in the `Makefile` and nowhere else (§8). CI invokes `make ci`; it does not
re-spell the steps, so the local gate and the CI gate cannot drift.

Nothing merges to `main` red. Never `git commit --no-verify`.

### 6.4 Pre-commit (fast subset)
`ruff check --fix`, `ruff format`, and `mypy backend/app/engine` only. Pytest is deliberately **not**
in pre-commit — a minute-long commit hook gets bypassed, and a bypassed hook is worse than no hook.

---

## 7. The two regression gates

These are the tests that make the project's central claim falsifiable. Both run inside `pytest -q`,
so they gate every commit.

### 7.1 False-alarm regression — `regression/test_false_alarm_rate.py`
A committed clean fixture (`fixtures/clean_station_year.parquet`, real observations, no injection)
must produce **at most `K` alerts**. If a change raises the count, CI fails.

- `K` is stored in `benchmarks/thresholds.json`, not hardcoded in the test, and is set once from a
  measured baseline run at P5 — never adjusted upward to make a red build green.
- Raising `K` requires an ADR stating what was traded for it.

### 7.2 EEPR regression — `regression/test_eepr.py`
A committed fixture of **real** extreme events pulled from the station history (a heatwave, a cyclone
pressure drop) must stay **unflagged**. Zero tolerance: any flag fails the build.

Together these bracket the failure the whole design is about: 7.1 alone can be satisfied by a
detector that never fires; 7.2 alone by one that fires constantly. Neither passes both by accident.

---

## 8. Property-based tests (`hypothesis`) — ROADMAP §16.2

| ID | Property | File |
|---|---|---|
| PROP-01 | `Td ≤ T` for any generated series, any seed, any duration | `test_physics_invariants.py` |
| PROP-02 | Every feature at time `t` is computable from data `≤ t` (no leakage) | `test_no_leakage.py` |
| PROP-03 | Fused score `F ∈ [0,1]`; channel contributions sum to 1 | `test_fusion_bounds.py` |
| PROP-04 | A correction never mutates the raw observation row | `test_raw_immutability.py` |
| PROP-05 | Generator and FaultLab output byte-identical for a fixed seed | `test_determinism.py` |

PROP-01's strategy also asserts the generator's other physical invariants from §6.4: relative
humidity strictly positive and bounded above, and pressure tendency inside its physical limit.

These five are the highest-leverage tests in the project. Physics invariants are exactly what
property-based testing exists for, and they hold for inputs no example-based test would think to try.

---

## 9. Number-provenance check — design, and the problem it has to solve

§14.6 requires a CI check that scans `docs/` and `README.md` for numeric patterns outside generated
blocks and fails the build on an unsourced metric.

**Problem:** a naive grep also fires on legitimate non-metric numbers — coverage floors,
display-band edges in the API docs, severity thresholds, section references.

**Design decision:** the check operates on an explicit-allow basis, not a blocklist.

- Files carrying a `<!-- GENERATED — DO NOT EDIT -->` header are skipped wholesale
  (`docs/BENCHMARKS.md`, `docs/figures/*`).
- Anywhere else, a numeric literal must sit on a line carrying an inline
  `<!-- threshold: <reason> -->` marker, or the build fails.
- The marker is valid only for *configured thresholds and targets* we chose. It is never valid on a
  **measured result**. Measured numbers appear only in generated files.
- Preferred over the marker where possible: don't restate the number at all — point at the config
  file that holds it, as §5 of this file does.

This distinction is the whole point: a threshold is an input we chose, a metric is an output we
measured, and only the second class can be silently wrong in a way that misleads a judge.

Implemented at P0 as `scripts/check_number_provenance.py`, wired into `make ci`.

---

## 10. The TDD contract (ROADMAP §1)

```
RED -> GREEN -> REFACTOR, at task granularity:

  1. Write the acceptance test. Run it. Watch it FAIL.
     A task without a failing test is not a task, it is a wish.
  2. Implement the minimum that makes it pass. Typed, docstringed, under 400 lines.
  3. Run the task's exact gate command. Capture stdout/stderr/exit code.
  4. PASS -> commit -> update docs/STATE.md.
     FAIL -> diagnose, add a minimal reproducing test, patch, rerun. MAX 3 CYCLES.
     On the 2nd failure, load a debugging skill before attempting the 3rd.
     On the 3rd, STOP and write docs/BLOCKERS.md. Move to an independent task.
```

**Bug fixes use the Prove-It pattern:** reproduce the bug in a failing test *before* attempting a
fix. The test that failed before and passes after is the proof; "seems right" is not done.

---

## 11. Forbidden in tests — non-negotiable (§1.1)

- Never delete, skip, `xfail`, comment out, or narrow a failing test to make a suite pass.
- Never mock, stub, or patch the unit actually under test. Preference order:
  **real implementation → fake → stub → mock**. Mock only at true external boundaries.
- Never hardcode an expected value copied out of actual program output. Derive it independently,
  from a published constant, or by hand.
- Never assert on internal call sequences where an output assertion is available. Test state, not
  interactions — otherwise every refactor breaks the suite for no reason.
- Never let a `TODO`, `FIXME`, `pass  # implement later`, or `raise NotImplementedError` survive
  into a phase-green tag.
- Never lower a coverage floor or raise `K` to turn a build green.

---

## 12. Phase mapping — when each suite comes online

| Phase | Suites that must be green | Gate command |
|---|---|---|
| P0 | Harness wired, empty-but-passing; provenance check live | `make ci` |
| P1 | `property/test_physics_invariants.py`, `test_determinism.py` | `make data-verify` · `pytest tests/property -q` |
| P2 | FaultLab round trip, label emission | `make faultlab-verify` |
| P3 | `test_no_leakage.py`, baseline harness | `make bench-baselines` |
| P4 | `unit/channels/*` | `pytest tests/unit/channels -q` |
| P5 | `test_fusion_bounds.py`, **both regression gates** | `make bench-ablation` |
| P6 | `integration/*` | `pytest tests/integration -q` |
| P7 | `integration/api/*`, WebSocket | `pytest tests/integration/api -q` |
| P8 | Vitest + Playwright smoke | `npm run build` · Playwright green |
| P9 | Everything, on a clean clone with no network | `docker compose up --build` + health checks |

---

## 13. Open items

- **`K` (false-alarm ceiling) is unset** until a measured baseline exists at P5. Until then
  `regression/test_false_alarm_rate.py` asserts only "runs without error"; it becomes a real gate
  the moment `benchmarks/thresholds.json` is populated. Tracked in `docs/STATE.md`.
- **Playwright in CI** — decide at P8 whether the smoke test runs in GitHub Actions (needs a browser
  install step) or locally only. Defaulting to CI; revisit if it slows the gate materially.
- **Station-holdout split** (§14.1, train on the first group of stations, test on the rest) needs
  enough vendored stations to be meaningful. If P1 lands fewer than planned, the split degrades to a
  documented subset and the limitation is stated in `BENCHMARKS.md` rather than quietly dropped.
