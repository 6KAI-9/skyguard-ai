# SKYGUARD AI — AUTONOMOUS BUILD ROADMAP
### SIH 2026 · PS 26073 · AI/ML-Based Intelligent Anomaly Detection for Automatic Weather Stations
**Theme:** Disaster Management · **Category:** Software · **Sponsor:** Ministry of Earth Sciences / IMD

> **What this file is.** The single source of truth for an autonomous Claude Code agent building this project end to end: data acquisition → repo scaffold → ML engine → API → dashboard → benchmarks → containerised demo → submission artefacts. It is written to be executed, not admired. Every phase has an entry condition, a machine-checkable exit gate, and a named owner.
>
> **Read this whole file before writing a single line of code.** Then execute §0.

---

## 0. BOOTSTRAP PROTOCOL — do this first, in this order

```bash
# 0.1 — Establish workspace and version control BEFORE anything else
mkdir -p skyguard-ai && cd skyguard-ai
git init && git branch -M main
mkdir -p docs benchmarks/results data/raw data/interim data/processed
```

**0.2 — Generate the agent's own operating files.** Create these four before any feature work:

| File | Purpose | Who writes it | Hand-editable? |
|---|---|---|---|
| `CLAUDE.md` | Permanent project instructions: commands, conventions, invariants, forbidden actions. Distilled from §1, §2, §16 of this file. | Agent, once | Yes |
| `docs/STATE.md` | The ledger. Current phase, task checkboxes, last green commit SHA, next action, blockers. **Updated after every green gate.** | Agent, continuously | No |
| `docs/DECISIONS.md` | Append-only ADR log. Every dependency added, every algorithm chosen over an alternative, one paragraph each. | Agent, on every decision | No |
| `docs/BLOCKERS.md` | Escalations. Written only when the 3-strike repair loop fails. Human reads this. | Agent, on escalation | Human replies inline |

**0.3 — Invoke supporting skills now, not later.** Load `engineering:architecture` to draft the initial ADRs and `engineering:testing-strategy` to draft `docs/TEST_PLAN.md`. Do this before scaffolding so the test harness shape is decided up front.

**0.4 — Confirm the ground truth.** Fetch the official PS 26073 text from `sih.gov.in`, save verbatim to `docs/PROBLEM_STATEMENT.md`, and diff its stated deliverables against §2 of this file. **If the official text contradicts anything here, the official text wins** — record the divergence in `DECISIONS.md` and adapt. Do not proceed on assumption.

**0.5 — Then and only then** begin Phase 1 (§17).

---

## 1. THE AUTONOMOUS EXECUTION LOOP

This is the mechanism that makes the build self-correcting. It operates at **task** granularity, not phase granularity — finer loops fail smaller and recover faster.

```
        ┌──────────────────────────────────────────────────────────┐
        │  READ docs/STATE.md → select next UNBLOCKED task          │
        └───────────────────────────┬──────────────────────────────┘
                                    ▼
        ┌──────────────────────────────────────────────────────────┐
        │  WRITE THE ACCEPTANCE TEST FIRST                          │
        │  A task without a failing test that proves it isn't done  │
        │  yet is not a task. It is a wish. Write the test, watch   │
        │  it fail, then implement.                                 │
        └───────────────────────────┬──────────────────────────────┘
                                    ▼
        ┌──────────────────────────────────────────────────────────┐
        │  IMPLEMENT — typed, docstringed, < 400 lines per module   │
        └───────────────────────────┬──────────────────────────────┘
                                    ▼
        ┌──────────────────────────────────────────────────────────┐
        │  VERIFY — run the task's exact gate command. Capture      │
        │  stdout, stderr, exit code. Exit code 0 or it failed.     │
        └───────────────┬──────────────────────────┬───────────────┘
                    FAIL│                          │PASS
                        ▼                          ▼
        ┌───────────────────────────┐   ┌──────────────────────────┐
        │  DIAGNOSE → add minimal    │   │  COMMIT (conventional)   │
        │  reproducing test → PATCH  │   │  UPDATE docs/STATE.md    │
        │  → rerun.                  │   │  UPDATE phase checkbox   │
        │  MAX 3 CYCLES.             │   └──────────┬───────────────┘
        └───────────┬───────────────┘              │
                    │ 3rd failure                   ▼
                    ▼                    ┌──────────────────────────┐
        ┌───────────────────────────┐   │  All phase tasks green?  │
        │  STOP. Write BLOCKERS.md: │   │  → run PHASE GATE        │
        │  • exact failing command  │   │  → git tag phase-N-green │
        │  • full traceback         │   └──────────────────────────┘
        │  • 3 hypotheses tried     │
        │  • minimal repro snippet  │
        │  • what human input is    │
        │    needed to unblock      │
        │  Then move to the next    │
        │  INDEPENDENT task. Never  │
        │  block the whole build on │
        │  one stuck task.          │
        └───────────────────────────┘
```

**Escalation trigger for `engineering:debug`:** on the 2nd failed repair cycle, load that skill before attempting the 3rd. Do not brute-force a 4th.

### 1.1 Forbidden actions — non-negotiable

These are the failure modes that make agent-built projects collapse under judge scrutiny. Violating any of them invalidates the phase.

- **Never** delete, skip, `xfail`, comment out, or narrow the scope of a failing test to make a suite pass.
- **Never** mock, stub, or patch the unit actually under test.
- **Never** hardcode an expected value by copying it out of an actual (possibly wrong) program output. Expected values come from independent derivation, published constants, or hand-computed cases.
- **Never** write a performance number, accuracy figure, or metric into any document, README, slide, or comment by hand. Numbers enter documents **only** by programmatic copy from `benchmarks/results/*.json`. See §14.6.
- **Never** modify anything under `data/raw/` or `faultlab/scenarios/test/` after they are sealed.
- **Never** `git commit --no-verify`. Never force-push `main`.
- **Never** add a dependency without a one-line justification in `DECISIONS.md`.
- **Never** declare a phase green without the gate command's exit code 0 present in the session transcript.
- **Never** block the build on network availability. If a download fails, fall back to the synthetic generator (§6.4) and log the fallback loudly.
- **Never** let a `TODO`, `FIXME`, `pass  # implement later`, or `raise NotImplementedError` survive into a phase-green tag.

### 1.2 Context and parallelism discipline

- **One phase per Claude Code session.** `docs/STATE.md` is the handoff contract between sessions. If it doesn't fully describe where you are, it's wrong.
- **Parallelise with subagents** where the dependency graph allows: frontend build, test authoring, and documentation generation can all run concurrently with ML work once the API contract is frozen (§17, Day 2).
- **Files stay under 400 lines.** When a module crosses it, split by responsibility, not by line count.
- **Commit granularity:** one commit per green task. Conventional commits (`feat:`, `fix:`, `test:`, `docs:`, `perf:`, `refactor:`, `chore:`).
- **Tag every phase gate:** `git tag -a phase-3-green -m "<gate command> exit 0"`.

---

## 2. CRITICAL REVIEW OF THE SOURCE MATERIAL — what I kept, cut, and why

You supplied two documents that **materially contradict each other**. Building from both produces an incoherent project. This roadmap resolves the conflict explicitly.

**The 62-point SkyGuard blueprint is the spine.** It is strategically correct: three variables, software-only, hybrid evidence, extreme-event preservation, FaultLab, honest metrics. Its §30 ("What NOT to Do") is the best page in either document.

**The "Principal Meteorological Systems Architect" prompt is scope inflation and is largely discarded.** It violates at least four of the 62-point document's own rules. Specifics:

| Element in the maximalist prompt | Verdict | Reasoning |
|---|---|---|
| 8 sensor parameters (T, RH, Td, P, WS, WD, Rain, SR) | **CUT to 3 + derived** | PS 26073 and the blueprint both centre on T/P/RH. Every added parameter multiplies the data-acquisition surface, the fault taxonomy, the test matrix, and the failure modes, while adding zero novelty. Dew point and vapour pressure are **derived**, not measured — they cost nothing and buy the strongest physics in the whole system (§10.4). |
| Tier 4 spatial IDW/kriging across 48 stations | **DEMOTED to P3 stretch** | IDW assumes the neighbour field is smoother than the fault signal. Indian AWS stations available in free datasets are 100–400 km apart; at that spacing, genuine mesoscale variability swamps a 3σ threshold and you manufacture false alarms. Ship it only if you can *measure* that it reduces FAR on a clean holdout. Reframed as **reanalysis corroboration** (§10.6) which is available everywhere and actually works. |
| LSTM autoencoder as core Tier 5 | **DEMOTED to P3, gated** | The blueprint's own §30 says don't start with LSTM before baselines work. A per-station LightGBM on lag + cyclic features will beat an under-trained LSTM on months of hourly data, trains in seconds on a laptop, and is SHAP-explainable. Ship the deep model only if it beats the GBM on the sealed test set. |
| MissForest / MICE imputation core | **REPLACED, kept as baseline** | MICE treats the three variables as exchangeable columns and ignores the temporal structure that carries almost all the information here. It is slow, poorly suited to streaming, and will lose to a temporal model. Keep MICE and KNN **as comparators to beat** in the correction benchmark (§13.4) — beating a named standard method is a stronger claim than using it. |
| `F1 > 93%` as a pre-declared success criterion | **DELETED** | This number is meaningless without a fault-severity distribution. Inject 40σ spikes and any threshold detector clears 99%. Inject 1.5σ drifts and nothing clears 60%. Declaring the target before defining the benchmark is backwards and invites the exact "do not claim 99% accuracy" failure the blueprint warns against. Replaced with a **protocol** (§14) and **severity-stratified reporting**. |
| `> 1000 readings/second` throughput | **REDEFINED** | Undefined benchmark: batch size? cold or warm feature cache? feature computation included? single station or fanned across 50? Replaced with a precisely specified throughput harness (§14.5). |
| WMO-No.8 "compliance" | **REWORDED to "aligned with"** | You cannot claim compliance with an instrument-and-methods guide without instruments or certification. "QC design aligned with WMO-No.8 principles" is defensible; "WMO-compliant" is not, and a MoES judge will know the difference. |
| ESP32 / Edge AI in the core deliverable | **CUT — confirmed** | PS 26073 is filed under the **Software** category. Hardware in the core deliverable is a category violation risk. It stays exactly where the blueprint put it: a slide labelled *future scope*, with the argument that the ingestion API is source-agnostic. |
| Autonomous bash mega-script that scaffolds everything in one shot | **CUT** | A single 300-line unverified scaffold script has no failure isolation. Replaced with the task-granular loop in §1, where every step has its own gate. |

**What I harvested from the maximalist prompt:** the QC flag-code discipline, the hard physical bounds table, the explicit validation command per phase, the multivariate cross-check framing, and the psychrometric constraint `T ≥ Td`. Those are genuinely good and are folded into §5 and §10.

---

## 3. BINDING CONSTRAINTS — read before planning anything

These come from your actual situation and they dominate every technical choice below.

| Constraint | Consequence for this build |
|---|---|
| **Working prototype due 20 September 2026** (college internal hackathon). Today is 30 August 2026. **~21 days.** | This is the binding constraint. The 62-point document is a 10–12 week plan. §17 compresses it into 21 days with a **hard feature freeze on Day 18**. Anything not in the MVP column of §17.1 does not get built before the internal round. |
| **Zero runtime budget.** No paid inference, datasets, APIs, or hosting. | Everything runs on CPU on a laptop. No LLM calls in the product. No paid weather API. Free datasets only (§6). Deployment = `docker compose up` on localhost. Free-tier Colab/Kaggle used only for one-off model training experiments, never in the runtime path. |
| **6-person team; 5 members cannot carry algorithmic complexity.** | The work is partitioned so that the ML core is one person's surface (`backend/app/engine/`) and the other five own well-bounded, learnable, independently-testable surfaces. See §18. The API contract is frozen on **Day 2** so the three frontend/data/docs members are never blocked waiting on ML. |
| **Demo must not depend on the internet.** | No live map tile CDN (§15.3 — this is a real demo-killer). No live weather API. Dataset vendored locally with checksums. Models committed as artefacts. A deterministic seed makes every demo run byte-identical. |
| **Tooling available:** Claude Code (terminal), Cursor, PyCharm Pro, VS Code, GitHub Student Pack, Azure for Students credits. | Use GitHub Actions (free for public repos) for CI. Use Git LFS (Student Pack) for the demo dataset if it exceeds 50 MB. **Do not make Azure a dependency** — credits expire and a cloud dependency is a demo risk. |

---

## 4. WHAT THE SYSTEM IS — the one-paragraph technical thesis

SkyGuard AI is a **trust layer** that sits between an Automatic Weather Station stream and every downstream consumer of it. For each incoming observation of temperature, pressure and relative humidity it answers four questions in order: *is this abnormal* (detection), *why* (explanation and root-cause attribution, including **which sensor** is at fault), *is this instrument degrading* (health and drift forecasting), and *what value is probably correct* (confidence-gated correction with the raw observation preserved immutably). Its distinguishing claim is the inverse of a conventional anomaly detector: it is built to **keep** genuine extreme weather while **rejecting** sensor failure that mimics it, and it does so using thermodynamic coherence between the three variables rather than thresholds on any one of them.

**Tagline:** Detect · Explain · Predict · Repair.
**One-line USP:** *An explainable, real-time sensor-trust engine that separates genuine extreme weather from faulty AWS observations, predicts sensor degradation, and safely reconstructs corrupted values while never destroying the original.*

---

## 5. SYSTEM ARCHITECTURE

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  SOURCES                                                                     │
│  Historical station obs (vendored Parquet)  │  FaultLab replay  │  Live sim  │
└────────────────────────────────┬────────────────────────────────────────────┘
                                 ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  INGESTION  —  POST /observations  ·  WebSocket producer  ·  batch loader    │
│  Schema validation · unit normalisation · UTC timestamps · dedupe · raw store│
└────────────────────────────────┬────────────────────────────────────────────┘
                                 ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  QC LAYER 0  —  hard physical bounds, missingness, heartbeat, monotonic time │
│  Emits QC flag code. Erroneous values do NOT enter feature computation.      │
└────────────────────────────────┬────────────────────────────────────────────┘
                                 ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  FEATURE ENGINE (Polars)  —  lags · rolling robust stats · Δ and rate ·      │
│  cyclic time · derived Td, e, es · station-relative z · run-length state     │
└────────────────────────────────┬────────────────────────────────────────────┘
                                 ▼
┌──────────┬──────────┬──────────┬──────────────────┬─────────────────────────┐
│  A       │  B       │  C       │  D               │  E                      │
│ Statist. │ Isolation│ Temporal │ Thermodynamic +  │ Persistence /           │
│ + range  │  Forest  │ residual │ multivariate     │ context                 │
│          │  / ECOD  │ (LightGBM)│ coherence       │                         │
└────┬─────┴────┬─────┴────┬─────┴────────┬─────────┴────────┬────────────────┘
     └──────────┴──────────┴──────────────┴──────────────────┘
                                 ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  FUSION  —  calibrated logistic fusion of A–E  (fixed-weight variant as      │
│             transparent fallback + ablation)                                 │
└────────────────────────────────┬────────────────────────────────────────────┘
                                 ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  ★ EXTREME-EVENT GUARD ★  —  the signature component.                        │
│  Down-weights the anomaly score when persistence, bounded trajectory and     │
│  thermodynamic coherence indicate a REAL meteorological event.               │
└────────────────────────────────┬────────────────────────────────────────────┘
                                 ▼
     ┌───────────────┬───────────────┬───────────────┬──────────────────┐
     ▼               ▼               ▼               ▼                  ▼
┌──────────┐  ┌────────────┐  ┌────────────┐  ┌────────────┐  ┌──────────────┐
│ Severity │  │ Root cause │  │ Explainable│  │ Sensor     │  │ Confidence-  │
│ + trust  │  │ + FAULTY   │  │ AI         │  │ health &   │  │ gated        │
│ score    │  │ VARIABLE   │  │ (exact     │  │ degradation│  │ correction   │
│          │  │ attribution│  │  decomp +  │  │ risk       │  │ + audit log  │
│          │  │            │  │  SHAP)     │  │            │  │              │
└────┬─────┘  └─────┬──────┘  └─────┬──────┘  └─────┬──────┘  └──────┬───────┘
     └──────────────┴───────────────┴───────────────┴────────────────┘
                                 ▼
        PostgreSQL/TimescaleDB (raw immutable + derived) ──► WebSocket ──► Dashboard
```

**Critical design rule:** the raw observation table is **append-only and never updated**. Corrections live in a separate `corrections` table referencing the raw row. This is non-negotiable — it is both good data governance and a direct answer to the judge question "can we trust your correction?"

---

## 6. DATA ACQUISITION — concrete, free, offline-safe

The single most common failure of hackathon ML projects is a vague dataset plan. This section is prescriptive.

### 6.1 Source ladder — try in order, stop at first success

| # | Source | What it gives | Access | Licence note |
|---|---|---|---|---|
| 1 | **Meteostat** (`pip install meteostat`) | Hourly station observations for Indian stations: `temp`, `dwpt`, `rhum`, `pres`. Exactly the three variables plus dew point. | Python library, no API key, free | Derived from NOAA/DWD; **non-commercial** use — fine for SIH, cite it |
| 2 | **NOAA ISD / ISD-Lite** (NCEI) | Hourly global surface obs incl. Indian stations: air temp, dew point, sea-level pressure. **Ships per-observation QC flags.** | Direct HTTPS bulk download, no key | US Government public domain |
| 3 | **Open-Meteo Historical (ERA5 archive)** | Hourly `temperature_2m`, `relative_humidity_2m`, `surface_pressure` for any lat/lon | Free HTTP API, no key | Free for non-commercial |
| 4 | **NASA POWER** | Hourly/daily T, RH, P | Free HTTP API, no key | Public |
| 5 | **Synthetic physics generator** (§6.4) | Everything, deterministically | Local, always available | Ours |

**Source 2 is strategically important and you must not skip it.** ISD carries quality-control flags assigned to real observations. That gives you a **real-labelled validation set** — actual bad data flagged by an operational system — to complement your synthetic FaultLab labels. Almost no competing team will have this. It converts the hardest judge question ("your faults are synthetic, so how do you know it works?") from a weakness into a prepared strength. See §14.4.

### 6.2 Target dataset shape

- **Stations:** 8–15 Indian stations spanning climate zones (coastal humid, inland arid, high-altitude, monsoon-heavy). Name them in `docs/DATASET_CARD.md`.
- **Period:** ≥ 3 years hourly, so you have multiple monsoon cycles and genuine extremes (heatwaves, cyclone pressure drops) inside the record.
- **Volume:** ~26k rows/station/year → ~1M rows total. Trivial on a laptop with Polars.
- **Format:** Parquet, one file per station, in `data/raw/`.

### 6.3 Acquisition rules

```bash
make data          # idempotent; skips anything already present with a matching checksum
make data-verify   # recomputes SHA-256 against data/MANIFEST.json, exit 1 on mismatch
```

- `data/raw/` is **gitignored**; `data/MANIFEST.json` (paths + SHA-256 + row counts + source + retrieval timestamp) **is committed**.
- One small station-year Parquet (< 20 MB) **is committed** as `data/demo/` so the demo runs on a fresh clone with zero network.
- `docs/DATASET_CARD.md` documents: source, licence, station IDs and coordinates, period, sampling interval, units, timezone convention, missingness rate per variable, known gaps, and **whether `pres` is station-level or mean-sea-level** (Meteostat reports MSL — this matters; record it).
- Run `data:explore-data` on the raw pull and commit the profile to `docs/DATA_PROFILE.md`. Do not proceed to feature engineering before reading it.

### 6.4 Synthetic physics generator — the guaranteed fallback

`backend/app/engine/simulator/generator.py`. Must be physically coherent, not three independent random walks.

- **Temperature:** seasonal sinusoid + diurnal sinusoid phase-locked to solar elevation + AR(1) synoptic noise.
  `T(t) = T̄(doy) + A_d(doy)·sin(2π(h − h_peak)/24) + ε_syn(t)`, with `ε_syn` an AR(1) process (ρ ≈ 0.9 hourly) — **not** white noise, or every real detector will look artificially good.
- **Pressure:** slow synoptic random walk + **semidiurnal atmospheric tide** (S2, amplitude ~1–2 hPa, maxima near 10:00 and 22:00 local solar time). Including the tide is what makes pressure residuals tight enough to be a sensitive fault detector.
- **Humidity:** generate **vapour pressure `e`** as the primitive state variable (slowly varying, air-mass property), then derive `RH = 100·e/e_s(T)`. This is the physically correct direction and it automatically produces the real diurnal RH swing that is anti-correlated with T. Generating RH directly and hoping it correlates with T is wrong and will make your multivariate channel look better than it is.
- Deterministic under a seed. `generator.py --station AWS-042 --days 365 --seed 42` must be byte-reproducible.

**Property-based test (use `hypothesis`):** for any seed and any duration, the generated series must satisfy `Td ≤ T` at every timestep, `0 < RH ≤ 100`, and `|dP/dt| < 10 hPa/h`. Physics invariants are exactly what property-based testing is for.

### 6.5 Units, conventions, and the boring things that break demos

| Quantity | Unit | Convention |
|---|---|---|
| Timestamp | ISO 8601, **UTC**, timezone-aware | Store UTC. Display IST (`Asia/Kolkata`). Never store naive datetimes. |
| Temperature | °C | one decimal |
| Pressure | hPa | **state explicitly** whether station or MSL in every schema and the dataset card |
| Relative humidity | % | 0 < RH ≤ 100 (RH = 0 is physically implausible at surface; treat as suspect) |
| Dew point | °C | derived, never ingested as truth |
| Vapour pressure | hPa | derived |
| Station ID | string | `AWS-###` internally; map real WMO/ICAO IDs in the station table |

Write a single `units.py` with the conversion and validation functions and let nothing else parse a unit.

---

## 7. TECHNOLOGY STACK — chosen per layer, with reasons

Every choice below is justified against an alternative. Record any deviation in `DECISIONS.md`.

| Layer | Choice | Why this and not the obvious alternative |
|---|---|---|
| Language (engine/API) | **Python 3.12** | Non-negotiable for the ML ecosystem. |
| Dependency management | **`uv`** + `pyproject.toml` + `uv.lock` | 10–100× faster than pip/poetry, single tool for venv + resolve + lock, exact reproducibility. Matters when six people on six laptops must get identical environments in 21 days. |
| API | **FastAPI + Pydantic v2** | Native async for WebSockets, auto-generated OpenAPI (which is what unblocks the frontend team on Day 2), and Pydantic v2 validation is the ingestion QC layer for free. |
| Dataframes | **Polars** (Pandas only at library boundaries) | Lazy evaluation and native rolling/`group_by_dynamic` window ops make the feature engine 5–20× faster and, more importantly, expressible in one query plan instead of a loop. |
| Classical ML | **scikit-learn** (`IsolationForest`, `RobustScaler`, `MinCovDet`, `LogisticRegression`, `IsotonicRegression`) | Everything the detection stack needs, CPU-fast, zero GPU. |
| Outlier detection extras | **PyOD** (`ECOD`) — optional | ECOD is parameter-free and tail-aware; a cheap second opinion to Isolation Forest. Add only if it earns a place in the ablation table. |
| Temporal model | **LightGBM** regressor per station per variable | Trains in seconds on 3 years of hourly data, beats an under-trained sequence model at this data scale, and is exactly SHAP-explainable via TreeSHAP. A GRU/LSTM is P3 and must beat this to ship. |
| Deep model (P3 only) | **PyTorch** GRU autoencoder | CPU-only. Ships **only** if it improves sealed-test F1 or EEPR over LightGBM. If it doesn't, say so in the deck — "we tested it and it didn't earn its place" is a strong answer, not a weak one. |
| XAI | **Exact linear decomposition** (primary) + **TreeSHAP** on the temporal model (secondary) | The fusion is linear in five normalised evidence scores, so contributions are *exact and free* — no approximation, no sampling, no latency. This is better than bolting KernelSHAP onto an Isolation Forest, which is slow and approximate. Reach for SHAP where it's actually exact. |
| Database | **PostgreSQL 16 + TimescaleDB** (compose) with **SQLite + WAL** fallback | Timescale hypertables and continuous aggregates are the right answer for time-series and it demos well. SQLite via `aiosqlite` keeps the test suite fast and gives every teammate a zero-Docker dev path. Switch on `DATABASE_URL`; keep Timescale-specific DDL in a conditional migration. |
| ORM / migrations | **SQLAlchemy 2.0 async + Alembic** | Typed 2.0 style. Migrations are mandatory — schema drift across six laptops is a guaranteed Day-15 crisis otherwise. |
| Realtime | **Native FastAPI WebSockets** + in-process asyncio pub/sub | Redis and Kafka are scale-up slides, not MVP dependencies. Adding a broker buys nothing at 15 stations and costs a container that can fail live. |
| Frontend | **Next.js 15 (App Router) + TypeScript strict + Tailwind v4 + shadcn/ui** | App Router for streaming/server components, shadcn because it is copy-in components (no runtime dependency, fully restyleable — important given §15.1). |
| Charts | **Recharts** default; **uPlot** if the live stream chart drops frames | Recharts is declarative and fast enough for ~2k points. uPlot handles 100k+ if the stream buffer grows. Measure before switching. |
| Map | **MapLibre GL with locally-served assets**, or **static India GeoJSON + D3** | See §15.3. Do not use a hosted tile CDN. |
| Client state | **TanStack Query** (server state) + **Zustand** (stream buffer) | Don't put a WebSocket ring buffer in React Query's cache. |
| Testing (py) | **pytest + pytest-asyncio + hypothesis** | `hypothesis` for physics invariants (§6.4) is the highest-leverage testing decision in this project. |
| Testing (ts) | **Vitest** + **Playwright** smoke test | One Playwright test that loads the dashboard, injects a fault, and asserts an alert appears is worth twenty unit tests. |
| Lint / types | **ruff** (lint+format), **mypy --strict** on `engine/` only | Strict typing on the ML core where correctness matters; pragmatic elsewhere. |
| CI | **GitHub Actions** (free, public repo) | Gate: ruff → mypy → pytest → build frontend → docker build. Nothing merges to `main` red. |
| Containerisation | **Docker Compose** | `docker compose up --build` is the deliverable. |
| Experiment tracking | **JSON run manifests** in `benchmarks/results/`, not MLflow | MLflow is another service to run and fail during a demo. A timestamped JSON with git SHA, seed, config hash, and metrics gives you full reproducibility with zero operational surface. Add MLflow post-internal if you want it. |

---

## 8. REPOSITORY LAYOUT

```
skyguard-ai/
├── CLAUDE.md                       # agent operating instructions
├── README.md                       # generated last; quickstart + architecture + real metrics
├── Makefile                        # every gate command lives here, nowhere else
├── docker-compose.yml
├── pyproject.toml  ·  uv.lock
├── .github/workflows/ci.yml
├── .pre-commit-config.yaml
│
├── docs/
│   ├── STATE.md                    # THE LEDGER
│   ├── DECISIONS.md                # ADRs
│   ├── BLOCKERS.md                 # escalations
│   ├── PROBLEM_STATEMENT.md        # verbatim official PS text
│   ├── DATASET_CARD.md  ·  DATA_PROFILE.md
│   ├── TEST_PLAN.md  ·  TESTING_MATRIX.md
│   ├── BENCHMARKS.md               # GENERATED — never hand-edit
│   ├── API.md                      # generated from OpenAPI
│   ├── DEMO_SCRIPT.md  ·  JUDGE_QA.md
│   └── figures/                    # generated benchmark plots
│
├── data/
│   ├── MANIFEST.json               # committed
│   ├── raw/                        # gitignored
│   ├── interim/  processed/        # gitignored
│   └── demo/                       # ONE small committed Parquet for offline demo
│
├── models/                         # committed artefacts + model_card.json each
│
├── benchmarks/
│   ├── run_benchmark.py            # the ONLY thing that may produce metric numbers
│   ├── scenarios/                  # dev/ val/ test/ (test/ SEALED)
│   └── results/*.json
│
├── backend/
│   ├── Dockerfile
│   ├── main.py
│   ├── alembic/
│   ├── app/
│   │   ├── core/            config.py  logging.py  units.py  seeds.py
│   │   ├── db/              models.py  session.py  repositories/
│   │   ├── schemas/         observation.py  inference.py  station.py  faultlab.py
│   │   ├── api/v1/          observations.py  stations.py  alerts.py
│   │   │                    health.py  faultlab.py  feedback.py  models.py  ws.py
│   │   ├── engine/          # ← THE ML CORE. One owner.
│   │   │   ├── physics.py           # Td, e, es, invariants  (pure, no deps)
│   │   │   ├── qc_layer0.py         # hard bounds, missingness, heartbeat
│   │   │   ├── features.py          # Polars feature library
│   │   │   ├── channels/
│   │   │   │   ├── statistical.py   # A
│   │   │   │   ├── isolation.py     # B
│   │   │   │   ├── temporal.py      # C
│   │   │   │   ├── coherence.py     # D  ← the differentiator
│   │   │   │   └── persistence.py   # E
│   │   │   ├── fusion.py            # weighted + learned, calibration
│   │   │   ├── extreme_guard.py     # ★ signature component
│   │   │   ├── root_cause.py        # type + faulty-variable attribution
│   │   │   ├── explain.py           # exact decomposition + SHAP
│   │   │   ├── health.py            # health index, Theil–Sen drift, risk
│   │   │   ├── correction.py        # ensemble + confidence gate
│   │   │   ├── trust.py             # observation- and station-level trust
│   │   │   ├── registry.py          # model versioning + load/save
│   │   │   └── simulator/
│   │   │       ├── generator.py     # physics-coherent synthetic AWS
│   │   │       └── stream.py        # async ticker → pub/sub
│   │   ├── faultlab/        injectors.py  scenarios.py  labels.py
│   │   └── services/        ingestion.py  inference.py  alerting.py  feedback.py
│   └── tests/
│       ├── unit/  integration/  property/  regression/
│       └── fixtures/
│
└── frontend/
    ├── Dockerfile  ·  package.json  ·  tsconfig.json  ·  tailwind.config.ts
    └── src/
        ├── app/          page.tsx (command centre)
        │                 stations/[id]/page.tsx
        │                 alerts/[id]/page.tsx
        │                 health/page.tsx
        │                 faultlab/page.tsx
        ├── components/   station-map/  live-chart/  alert-feed/
        │                 xai-panel/  health-matrix/  faultlab-panel/
        │                 trust-badge/  correction-diff/
        ├── hooks/        use-live-stream.ts  use-stations.ts  use-alerts.ts
        ├── lib/          api.ts (generated from OpenAPI)  format.ts
        └── types/        api.ts (generated — never hand-written)
```

**Generate `frontend/src/types/api.ts` and `lib/api.ts` from the backend OpenAPI schema** (`openapi-typescript`). Hand-written API types drift and cause a Day-16 integration failure. This is also what makes the Day-2 contract freeze real.

---

## 9. AWS FAULTLAB — controlled fault injection with ground truth

FaultLab is a first-class product component, not a test utility. It is what makes the demo deterministic, what produces your labels, and what you show judges on a button press.

### 9.1 Fault taxonomy and injection mathematics

Parameters are drawn **from the station's own observed residual distribution**, not from arbitrary constants. `σ_r` = robust scale (MAD-based) of that station's temporal-model residuals on clean data.

| Type | Injection | Severity parameterisation |
|---|---|---|
| `SPIKE` | `x'(t₀) = x(t₀) + k·σ_r`, single sample | `k ∈ {3, 6, 12, 25}` → mild / moderate / severe / gross |
| `DROP` | `x'(t₀) = x(t₀) − k·σ_r` | same bands |
| `FROZEN` | `x'(t) = x(t_last_valid)` for `t ∈ [t₀, t₀+D]` | `D ∈ {3, 6, 12, 48} h` |
| `DRIFT` | `x'(t) = x(t) + r·(t − t₀)` | `r` chosen so total excursion reaches `k·σ_r` over `D`; include a slow case that is genuinely hard |
| `NOISE` | `x'(t) = x(t) + ε`, `ε ~ N(0, (m·σ_r)²)` | `m ∈ {2, 5, 10}` |
| `MISSING` | `x'(t) = NULL` for a controlled interval | `D ∈ {1, 3, 12} h` |
| `COMMUNICATION` | all variables absent; no heartbeat | `D ∈ {1, 6, 24} h` |
| `MULTIVARIATE` | perturb one variable so the **joint** state becomes physically inconsistent while each value stays individually in range (e.g. hold T, force RH so derived `Td > T`, or shift T so derived `e` jumps 3×) | subtle / obvious |
| `CALIBRATION_OFFSET` | `x'(t) = x(t) + c` step, permanent | `c ∈ {1, 3, 8}·σ_r` |

`CALIBRATION_OFFSET` is added beyond the blueprint's eight because a step-change bias is the most common real AWS failure and is the hardest to catch — it looks normal locally and only reveals itself against a baseline or a neighbour.

### 9.2 Injection realism rules — these matter more than the injectors

- **Realistic base rate.** Real AWS fault prevalence is roughly 0.5–5% of observations. Inject at that rate, not 20%. An inflated positive rate makes every metric look better and invalidates the whole benchmark.
- **Severity stratification is mandatory.** Every scenario suite must span all severity bands, and every reported metric must be broken out by band (§14.3). A single headline F1 hides that you only catch gross faults.
- **Never inject into the extreme-event holdout.** Real extremes stay clean so EEPR measures preservation, not detection.
- **Every injected fault carries a full label row:** `station_id, variable, fault_type, severity_band, t_start, t_end, injected_magnitude, scenario_id, seed`.
- **Seeded and reproducible.** `faultlab/scenarios/*.yaml` + seed → byte-identical output. Assert this in a test.

### 9.3 Three sealed suites

```
benchmarks/scenarios/
├── dev/    # seeds 1000-1099  — free use during development
├── val/    # seeds 2000-2099  — threshold selection, weight fitting, calibration
└── test/   # seeds 3000-3099  — SEALED. Opened ONCE, at Phase 7. Hash committed.
```

**The sealed test suite is opened exactly once**, for the final benchmark run. If you look at it during development and tune against it, your numbers are a lie and a judge who asks "how did you pick your threshold?" will find it. Commit the SHA-256 of `test/` on Day 5 and verify it at Phase 7.

### 9.4 Gate

```bash
make faultlab-verify
# asserts: determinism under seed, label completeness, base-rate within tolerance,
# severity coverage across all bands, zero injection into the extreme holdout,
# and test/ hash matches the committed value
```

---

## 10. THE DETECTION SCIENCE

### 10.1 Layer 0 — hard QC (before any feature is computed)

| Check | Rule | Flag |
|---|---|---|
| Physical range T | −40 ≤ T ≤ 60 °C | `3` erroneous |
| Physical range P | 850 ≤ P ≤ 1080 hPa | `3` |
| Physical range RH | 0 < RH ≤ 100 % | `3` |
| Psychrometric | `Td ≤ T` (exact, not empirical) | `3` |
| Missing | value is NULL | `9` |
| Heartbeat | no observation within 2× expected interval | `COMMUNICATION` |
| Time monotonic | `t > t_prev`; no duplicates | reject |

**QC flag codes:** `0` good · `1` inconsistent · `2` doubtful · `3` erroneous · `9` missing. Erroneous values must **not** enter rolling statistics — a single −999 sentinel poisons a 24-hour rolling mean and cascades false alarms for a day. Mask first, compute second.

### 10.2 The derived physics — `physics.py` (pure functions, no dependencies, 100% test coverage)

Saturation vapour pressure, **Alduchov–Eskridge (1996)** coefficients (more accurate than classical Magnus–Tetens 17.27/237.7):

```
e_s(T) = 6.112 · exp( 17.625·T / (243.04 + T) )        [hPa]
e      = e_s(T) · RH/100                                [hPa]  actual vapour pressure
γ      = ln(RH/100) + 17.625·T / (243.04 + T)
T_d    = 243.04·γ / (17.625 − γ)                        [°C]
```

Invariant, always: `T_d ≤ T`, with equality iff `RH = 100`.

### 10.3 Feature library (`features.py`, Polars)

Per station, per variable, computed causally (no future leakage — assert this in a test):

- Raw `T, P, RH`; derived `Td, e, es`
- First differences `ΔT, ΔP, ΔRH, Δe`, and rate-of-change per hour
- Lags 1, 2, 3, 6, 12, 24
- Rolling mean / std / **median / MAD** / min / max over 3, 6, 24, 168 h — **prefer median/MAD over mean/std**, because mean and std are themselves corrupted by the anomaly you're trying to detect
- Cyclic time: `sin/cos(2π·hour/24)`, `sin/cos(2π·doy/365)`
- **Station-relative z-score** against that station's own climatology for that hour-of-day and month — not a global threshold
- Run-length state: consecutive same-sign residuals, consecutive identical values, consecutive missing
- 3-hour **pressure tendency** (a WMO standard observation in its own right)
- Cross-variable: `T − Td` (dew point depression), `Δe`, `ΔT·ΔRH` sign product

### 10.4 ★ Channel D — thermodynamic coherence (the strongest idea in this system)

This is the technical core of the extreme-event claim and the fault-attribution claim. Understand it before implementing it.

**Actual vapour pressure `e` is an air-mass property. It changes slowly.** Relative humidity swings wildly through the day purely because `e_s(T)` changes; `e` itself does not. That asymmetry is the discriminator.

Worked example — the blueprint's own demo case:

```
Normal:   T = 31 °C, RH = 72 %  →  e_s ≈ 44.9 hPa,  e ≈ 32.3 hPa
T spikes: T = 55 °C, RH = 72 %  →  e_s ≈ 157.5 hPa, e ≈ 113.4 hPa
```

A temperature-sensor spike with RH unchanged implies actual vapour pressure **tripled in one minute**. Water vapour cannot appear from nowhere. That is physically impossible, and it is detectable without any threshold on temperature at all.

Now invert it. A **genuine heat surge** raises T while `e` stays roughly constant — so RH *falls* and `Δe ≈ 0`. The system keeps it.

Now attribute the fault:

| Observation | `ΔT` | `ΔRH` | `Δe` | Conclusion |
|---|---|---|---|---|
| T sensor spikes | large | ~0 | **large** | **T is the faulty sensor** |
| RH sensor spikes/sticks | ~0 | large | **large** | **RH is the faulty sensor** |
| Genuine warm-air advection | large | large (opposite sign) | **small** | **Real event — preserve** |
| Genuine air-mass change | moderate | moderate | moderate but *smooth and sustained* | **Real event — preserve** |

That table is your fault-attribution engine, your extreme-event guard, and your XAI narrative all at once. **Feature it on a slide.**

Channel D implementation:
1. **Hard violation:** `Td > T` → immediate score 1.0.
2. **Vapour-pressure jump:** `|Δe|` normalised against that station's empirical `|Δe|` distribution on clean data (use the 99.9th percentile as the scale).
3. **Robust Mahalanobis distance** on `[ΔT, ΔP, ΔRH, Δe]` with `MinCovDet` covariance fitted per station on clean data — captures joint inconsistencies the pairwise rules miss.
4. Combine 1–3 into `s_D ∈ [0,1]`.

### 10.5 Channels A, B, C, E

- **A — Statistical:** robust modified z-score `M_i = 0.6745(x_i − x̃)/MAD` on rolling windows, IQR fence, plus station-climatological percentile position. → `s_A`.
- **B — Isolation Forest:** fitted on the clean-training feature matrix; `contamination` set from the measured clean-data outlier rate, not left at `'auto'`. Convert `score_samples` to `[0,1]` by rank against the training-score distribution (raw IF scores are not comparable across fits). Optionally ensemble with ECOD. → `s_B`.
- **C — Temporal residual:** per station, per variable, a LightGBM regressor predicting `x(t)` from lags + rolling + cyclic features. `residual = |x − x̂|`, normalised by the station's robust residual scale `σ_r` from clean validation data. → `s_C`. **This is also the primary corrector (§13).**
- **E — Persistence/context:** run-length of same-sign deviations, variance-collapse detector (`Var(window) < ε` → `FROZEN`), missing-run length, CUSUM for step changes. Note the deliberate ambiguity: persistence *raises* suspicion for drift and *lowers* it for genuine extremes — that tension is resolved in the guard (§11.2), not here. Channel E outputs the raw persistence evidence; the guard decides what it means. → `s_E`.

### 10.6 Reanalysis corroboration (replaces spatial IDW)

Instead of interpolating between stations 300 km apart, compare each station's observation against the **ERA5 reanalysis value at that station's coordinates** (Source 3, §6.1), pre-downloaded offline. This gives an independent physical estimate available at *every* station with no spacing assumption. Large sustained deviation from reanalysis + coherent within-station physics → genuine local event. Large deviation + incoherent physics → sensor fault. Cheap, offline, and far more defensible than IDW at Indian station density.

**Ship this only if it measurably reduces FAR on the clean holdout.** Otherwise leave it as a documented, tested, unenabled path and say so.

---

## 11. FUSION, CALIBRATION, AND THE EXTREME-EVENT GUARD

### 11.1 Fusion — two variants, both reported

**Variant 1 — Fixed weights (transparent baseline).** Blueprint starting point:

```
F = 0.20·s_A + 0.20·s_B + 0.25·s_C + 0.25·s_D + 0.10·s_E
```

**Variant 2 — Learned fusion (recommended primary).** Logistic regression on `[s_A, s_B, s_C, s_D, s_E]` fitted on the **val** FaultLab labels:

```
P(fault) = σ(β₀ + Σ βᵢ·sᵢ)
```

Five coefficients. Exactly as interpretable as the weighted sum, but the weights are *learned from evidence* instead of guessed, and the output is a probability you can calibrate. Report **both**, plus the ablation table (§14.3), and let the numbers pick the winner. Caveat honestly in the deck: the fusion is fitted on synthetic labels, so its generalisation to unseen real fault modes is validated separately against the ISD QC flags (§14.4).

**Calibration:** isotonic regression on val. Only after calibration may you use the word "probability" in the UI. Before that, it is an *anomaly score*.

**Display bands:** `0.00–0.30` Normal · `0.30–0.60` Watch · `0.60–0.80` Suspicious · `0.80–1.00` Critical.

**Keep three numbers conceptually separate and never conflate them in the UI:**
| Number | Means |
|---|---|
| Anomaly score | how unusual this observation is |
| Detection confidence | how sure the model is about that judgement |
| Correction confidence | how sure the model is about the replacement value |

### 11.2 ★ The Extreme-Event Guard

A post-fusion gate `G ∈ [0,1]` that **reduces** the anomaly score when the evidence pattern indicates real weather. Final score `F* = F · (1 − λ·G)`.

`G` rises with:

1. **Persistence with structure** — the excursion lasts ≥ N intervals and its trajectory is smooth (bounded second difference), rather than a single sample returning to baseline.
2. **Bounded rate-of-change** — `|dx/dt|` stays inside that station's historical extreme percentiles (e.g. ≤ 99.9th of observed `|ΔT|`). Real weather moves fast; it does not teleport.
3. **Thermodynamic coherence intact** — `Δe` small or smoothly varying, `Td ≤ T` holds, `Td` evolving continuously. *This is the decisive term.*
4. **Cross-variable corroboration** — the co-movement matches a known physical signature. Convective downburst: T drops, P jumps, RH jumps, all within minutes. Heatwave: T high and sustained, RH low, `e` steady, P steady-high. Cyclone approach: P falls sustained and monotonically, RH rises, T falls.
5. **Reanalysis agreement** (if §10.6 is enabled) — ERA5 shows the same excursion.

`λ` is tuned on val to maximise EEPR subject to a recall floor on the fault suite. **Both effects must be reported** — a guard that preserves extremes by going blind to faults is worthless, and the ablation table (§14.3) is where you prove it doesn't.

### 11.3 Explainability — exact, not approximate

Because `F` is linear in five bounded evidence scores, each channel's contribution is `wᵢ·sᵢ / Σwⱼsⱼ` — **exact, deterministic, and free**. This is the primary XAI output and it drives the dashboard's contribution bar chart.

Second layer: **TreeSHAP** on the LightGBM temporal model tells you *which features* drove the residual (lag-1, hour-of-day, pressure tendency…). TreeSHAP on trees is exact and fast.

Third layer: a **plain-language template** generated from the top contributions plus the root cause, e.g.:

> *Temperature reported 55.3 °C against an expected 31.8 °C. The humidity reading did not change, which would require atmospheric water vapour to have tripled in one minute — physically impossible. The pressure reading is normal and the deviation lasted a single sample. Assessment: temperature sensor spike, not a weather event.*

That paragraph is what wins the judging round. Generate it from the evidence, never hardcode it.

Explicitly **do not** put KernelSHAP on the Isolation Forest. It is slow, approximate, and adds nothing you don't already get exactly.

---

## 12. ROOT CAUSE, ATTRIBUTION, AND SENSOR HEALTH

### 12.1 Root-cause classification — two stages

**Stage 1 (ships first): interpretable rule tree.** No labels needed, fully auditable:

```
missing run ≥ 2 and ALL variables absent      → COMMUNICATION
missing run ≥ 1                               → MISSING
Var(window) < ε or repeat-count ≥ N           → FROZEN
|Δx| > k·σ_r, isolated, returns next sample   → SPIKE / DROP (by sign)
persistent same-sign residual, monotone       → DRIFT
step change sustained at new level            → CALIBRATION_OFFSET
rolling std ratio > m                         → NOISE
s_D high, all values individually in range    → MULTIVARIATE_INCONSISTENCY
otherwise                                     → UNKNOWN
```

**Stage 2 (if time): supervised LightGBM multiclass** trained on FaultLab labels. Report the confusion matrix on the sealed test set and compare against Stage 1. If the tree wins, ship the tree — and say that you measured it.

### 12.2 Faulty-variable attribution

Beyond *what kind of fault*, report *which sensor*. Use the `ΔT / ΔRH / Δe` decision table in §10.4 plus per-variable residual magnitudes. Output: `{"faulty_variable": "temperature", "attribution_confidence": 0.91}`. Very few teams will have this. It converts "an anomaly occurred at AWS-042" into "AWS-042's temperature sensor is faulty; pressure and humidity remain trustworthy" — which is the difference between an alert and an *actionable* alert.

### 12.3 Sensor health index

```
health = 100 − w₁·anomaly_penalty − w₂·drift_penalty − w₃·missing_penalty − w₄·instability_penalty
```

Each penalty is an EWMA over a rolling window, bounded, so health moves smoothly and recovers. Clamp to `[0, 100]`. Per **variable**, not just per station — a station can have a healthy barometer and a dying hygrometer.

**Drift estimation: Theil–Sen slope** on the residual series, not OLS. Theil–Sen is robust to the outliers that are, by definition, everywhere in this data, and it yields a confidence interval for free.

**Degradation risk:** `LOW / MEDIUM / HIGH` from drift slope + CI, anomaly frequency trend, and health trajectory.

**Hard honesty rule:** report *time to threshold under a linear-continuation assumption, with a confidence interval*, and label it as exactly that. **Never output a predicted failure date.** You have no failure-history data to validate one, and a MoES judge will ask what it was validated against.

### 12.4 Trust score

```
observation_trust = 100 − anomaly_penalty − missingness_penalty − inconsistency_penalty − degradation_penalty
station_trust     = weighted aggregate over recent window and per-variable health
```

Present it as a **product-level reliability index**, explicitly not a scientific standard. Say so in the UI tooltip and in the deck. Overclaiming here is a cheap way to lose credibility.

---

## 13. CONFIDENCE-GATED CORRECTION

### 13.1 The ensemble

Three independent estimators for the suspect value:

1. **Temporal forecast** — the LightGBM model from Channel C.
2. **Robust local baseline** — rolling median / Kalman smoother over the surrounding window (uses *both* sides when correcting historical data; forecast-only when streaming).
3. **Multivariate conditional estimate** — regress the suspect variable on the other two plus lags. Powerful precisely because a single-sensor fault leaves the others intact: if T is bad but P and RH are good, `e` and the recent trajectory reconstruct T.

Fuse by inverse-MSE weighting, where each estimator's MSE is measured on clean validation data.

### 13.2 The confidence gate

```
correction_confidence  ← f(inter-estimator agreement, empirical residual quantiles, health of the OTHER sensors)
prediction_interval    ← empirical residual quantiles of the fused estimator on val

IF   estimator spread ≤ τ_spread  AND  PI width ≤ τ_width  AND  contributing sensors healthy
THEN auto-correct, write to corrections table
ELSE route to manual_review queue — DO NOT auto-correct
```

Thresholds `τ` are chosen on val by fixing an acceptable correction error budget, not by eyeballing.

### 13.3 Governance — non-negotiable

Every correction row stores: `observation_id, raw_value, corrected_value, method, confidence, prediction_interval, reason_text, model_version, created_at`. Raw is **never** mutated. A human override writes a `feedback` row; it does not edit history either. The audit trail is queryable and exportable.

### 13.4 Correction benchmark — beat named baselines

Report MAE and RMSE **per fault type per severity band** against:
last-value-carried-forward · linear interpolation · rolling median · **KNN imputer** · **MICE (`IterativeImputer`)** · SkyGuard ensemble.

Beating MICE and KNN by measurement is a far stronger claim than using them. Include the coverage of the prediction interval (does the 90% PI actually contain the truth 90% of the time?) — that is a calibration check most teams never think to run, and it is a genuinely impressive thing to show.

---

## 14. EVALUATION PROTOCOL — the section that separates this from every other entry

Most SIH teams build a detector and quote one F1 score. Judges who know the field ask three questions that kill that: *how did you split?*, *what's your false-alarm rate?*, and *what does each component actually add?* This section answers all three by construction.

### 14.1 Splitting — leakage-safe by design

- **Chronological, never random.** Random splitting on time series leaks the future into the past through lag features and inflates every metric.
- `train` = earliest period · `val` = middle · `test` = latest, **sealed**.
- **Additional station-holdout split:** train on stations 1–10, test on stations 11–15, to measure generalisation to an unseen station. This directly answers "does it work on a station you didn't train on?"
- Assert no leakage in a test: every feature at time `t` must be computable from data `≤ t`. Write it as a property test.

### 14.2 Metrics — all of them, on the same sealed test set

| Metric | Definition | Why it's here |
|---|---|---|
| Point-wise Precision / Recall / F1 / PR-AUC | per-observation | standard, but insufficient alone |
| **Event-level detection rate** | an event counts as detected if ≥1 point inside its window is flagged | point-wise F1 rewards long drifts unfairly; event-level is what an operator experiences |
| **Median detection delay** | samples from `t_start` to first flag | operationally the number that matters for a 12-hour drift |
| **False Alarm Rate per station-day** | flags on the *clean* holdout ÷ station-days | **the single most operationally important number.** An operator drowning in false alarms turns the system off. |
| **EEPR — Extreme Event Preservation Rate** | % of real extreme events in the holdout *not* flagged as faults | the signature metric; nobody else will report it |
| Root-cause accuracy + confusion matrix | multiclass | shows *how* you're wrong, not just that you are |
| Attribution accuracy | correct faulty-variable identification | §12.2 |
| Correction MAE / RMSE, PI coverage | vs 5 named baselines | §13.4 |
| Latency p50 / p95 / p99 | per-observation, end to end | real-time claim needs evidence |
| Throughput | §14.5 | ditto |

### 14.3 The baseline ladder and ablation table — mandatory

Run every row on the identical sealed test set. This table *is* your results slide.

| Model | P | R | F1 | FAR/station-day | EEPR |
|---|---|---|---|---|---|
| Fixed threshold | | | | | |
| Z-score | | | | | |
| IQR fence | | | | | |
| Rolling MAD | | | | | |
| Isolation Forest alone | | | | | |
| Temporal residual alone | | | | | |
| Hybrid, fixed weights | | | | | |
| Hybrid, learned fusion | | | | | |
| **+ Extreme-Event Guard** | | | | | |
| **Ablation: −A** | | | | | |
| **Ablation: −B** | | | | | |
| **Ablation: −C** | | | | | |
| **Ablation: −D** | | | | | |
| **Ablation: −E** | | | | | |

If an ablation shows a channel contributes nothing, **cut the channel and say you cut it**. "We tested five evidence sources, measured each one's contribution, and dropped the two that didn't earn their place" is a better answer than a five-channel diagram nobody validated. The blueprint's own §48 demands exactly this: prove the hybrid adds value before claiming novelty.

Every metric must also be reported **stratified by severity band** (§9.2). A gross-fault F1 of 0.98 and a mild-fault F1 of 0.41 is a real and interesting result; a single averaged number that hides both is not.

### 14.4 Real-label external validation — the differentiating move

Synthetic labels alone are the weak point of every FaultLab-style project. Three counters, in increasing strength:

1. **Parameterisation from reality** — fault magnitudes derive from each station's own residual distribution (§9.1), not from arbitrary constants.
2. **★ NOAA ISD quality flags** — ISD ships per-observation QC flags assigned by an operational system to *real* observations. Evaluate SkyGuard against them on a held-out ISD subset. This is real bad data with real labels. Report agreement, and hand-audit a sample of the disagreements — some will be cases where SkyGuard is right and ISD's flag is conservative, and that is a *great* thing to show a judge.
3. **Clean-data false-alarm audit** — run on unmodified real data with no injection. Every flag is either a genuine pre-existing data problem or a false positive. Manually inspect 20–30 and classify them. Report the split.

Item 2 alone likely puts your evaluation above the median SIH finalist. Do not skip it.

### 14.5 Performance benchmarks — precisely defined

```
LATENCY:    single observation, warm feature cache, all 5 channels + fusion + guard
            + root cause + correction, measured end-to-end inside the inference service.
            Report p50/p95/p99 over ≥ 10,000 observations. Hardware stated explicitly.

THROUGHPUT: batch ingestion via POST /observations with batch size 1,000, 15 stations
            interleaved, feature computation INCLUDED, database write INCLUDED,
            measured sustained over ≥ 60 s. Report observations/second and the
            exact hardware. No number is meaningful without the hardware line.
```

Do **not** pre-declare a target. Measure, report, and if it's slower than you want, profile and optimise — then report the improvement, which is a better story than an arbitrary threshold you happened to clear.

### 14.6 The number-provenance rule — enforce this mechanically

Every metric anywhere in the repo, README, deck, or report originates in `benchmarks/results/<timestamp>.json`, which records: git SHA, seed, config hash, dataset manifest hash, scenario suite hash, hardware string, and all metrics.

- `docs/BENCHMARKS.md` is **generated** by `make bench-report`. Its header says `<!-- GENERATED — DO NOT EDIT -->`.
- A CI check greps the repo for numeric patterns like `\d+(\.\d+)?%` in `docs/` and `README.md` outside generated blocks and **fails the build** on an unsourced metric.
- Deck numbers are transcribed by one named person (§18, Docs owner) from the generated file on Day 19, and from nowhere else.

This one rule prevents the single most damaging failure mode in hackathon judging: a placeholder number surviving into the presentation. The blueprint's own final line warns about it. Make it structurally impossible instead of relying on memory.

---

## 15. API AND FRONTEND

### 15.1 API contract — frozen Day 2, generated thereafter

```
POST   /api/v1/observations              ingest single or batch, returns inference verdicts
GET    /api/v1/stations                  list + current status + health + trust
GET    /api/v1/stations/{id}             station detail + digital-twin profile
GET    /api/v1/stations/{id}/history     time-window query, downsampled, observed vs expected
GET    /api/v1/stations/{id}/health      health series, drift estimate + CI, degradation risk
GET    /api/v1/alerts                    filter by severity, station, type, variable, time
GET    /api/v1/alerts/{id}               full XAI payload, evidence breakdown, correction
POST   /api/v1/alerts/{id}/feedback      human-in-the-loop label: confirmed / genuine / false alarm
POST   /api/v1/faultlab/inject           inject a fault into the live stream (the demo button)
GET    /api/v1/faultlab/scenarios        available scenarios
GET    /api/v1/models/status             loaded model versions, training dates, metric snapshot
GET    /api/v1/health                    liveness (deployment health, not sensor health — name it distinctly)
WS     /api/v1/ws/live                   live telemetry + verdicts + alerts
```

**Inference response schema** (this is what the whole system produces — get it right on Day 2):

```jsonc
{
  "station_id": "AWS-042",
  "timestamp": "2026-09-15T09:30:00Z",
  "observed":   { "temperature": 55.2, "pressure": 1006.2, "humidity": 72.1 },
  "derived":    { "dew_point": 48.9, "vapour_pressure": 113.4 },
  "qc_flags":   { "temperature": 2, "pressure": 0, "humidity": 0 },
  "anomaly": {
    "score": 0.981,
    "calibrated_probability": 0.967,
    "flagged": true,             // score reached the model's operating point (ADR-0083)
    "severity": "CRITICAL",      // the §11.1 band, raised to WATCH when flagged
    "detection_confidence": 0.967,
    "evidence": { "statistical": 0.94, "isolation": 0.88,
                  "temporal": 0.99, "coherence": 1.00, "persistence": 0.10 },
    "extreme_guard": { "G": 0.04, "verdict": "SENSOR_FAULT", "reasons": ["isolated_sample",
                       "vapour_pressure_discontinuity", "no_cross_variable_corroboration"] }
  },
  "root_cause":  { "type": "SPIKE", "faulty_variable": "temperature", "confidence": 0.94 },
  "explanation": {
    "contributions": [ { "channel": "coherence", "weight": 0.41 },
                       { "channel": "temporal",  "weight": 0.33 },
                       { "channel": "statistical","weight": 0.19 },
                       { "channel": "isolation",  "weight": 0.05 },
                       { "channel": "persistence","weight": 0.02 } ],
    "narrative": "Temperature reported 55.2 °C against an expected 31.8 °C. Humidity did not change, which would require atmospheric water vapour to have tripled in one minute — physically impossible."
  },
  "correction":  { "applied": true, "value": 31.7, "confidence": 0.94,
                   "prediction_interval": [30.9, 32.5], "method": "ensemble_v1",
                   "model_version": "skyguard-temporal-lgbm-1.2.0" },
  "trust_score": { "observation": 22, "station": 61 }
}
```

Freeze this on **Day 2**, publish the OpenAPI schema, generate TypeScript types from it, and stand up a mock server (`prism` or a FastAPI stub returning fixtures). The three frontend/data/docs teammates then work at full speed for two weeks without waiting on a single ML commit. **This is the highest-leverage scheduling decision in the entire plan.**

### 15.2 Dashboard pages

| Page | Content | Owner |
|---|---|---|
| **Command Centre** | Station grid with trust/health colour states, live counts (healthy / watch / critical), active alert stream, network map | Frontend A |
| **Station Detail** | T/P/RH charts with observed vs expected bands, anomaly score timeline, trust badge, digital-twin profile, anomaly history | Frontend B |
| **Alert Investigation** | Score, confidence, severity, root cause, **faulty variable**, XAI contribution bars, the narrative paragraph, raw-vs-corrected diff, accept/reject/flag-as-genuine buttons | Frontend B |
| **Sensor Health** | Health trend per variable, drift slope with CI, degradation risk, maintenance recommendation table | Frontend A |
| **FaultLab** | Station / fault type / severity / duration selectors, big obvious **INJECT** button, live detection latency readout | Frontend A |

### 15.3 Two frontend risks that will kill the demo if ignored

1. **Map tiles.** A hosted tile CDN (Mapbox, OSM tiles, CARTO) means the map is blank on venue wifi. **Fix:** render stations on a locally-bundled India GeoJSON via MapLibre with a local style, or skip the tiled map entirely and use `react-simple-maps`/D3 with a committed India TopoJSON. A crisp, fast, offline vector map of India with 15 pulsing station markers looks *better* than a slow satellite basemap. Decide this on Day 8, not Day 19.
2. **Chart performance under a live stream.** Recharts re-renders the whole SVG on each tick. **Fix:** cap the visible window (e.g. last 500 points) in the Zustand buffer, throttle updates to ~4 Hz, and memoise. If it still stutters, switch the live chart to uPlot. Test this with the stream running at demo rate on Day 15, not on Day 19.

### 15.4 Visual direction

Invoke the **`frontend-design`** skill before building the dashboard shell, and give it this brief: *an operations console for meteorologists, not a consumer analytics dashboard.* The visual reference points are instrument panels and synoptic charts — dense, calm, legible at a glance from three metres away (the judging distance), with colour reserved almost entirely for state (normal / watch / suspicious / critical). Resist the default dark-dashboard-with-neon-accents look; it is what every other team will ship. Then run **`design:accessibility-review`** (colour-blind-safe state palette is genuinely important when your entire UI encodes status in colour) and **`design:ux-copy`** on the alert and empty-state text.

---

## 16. TESTING MATRIX AND REGRESSION GATES

### 16.1 Behavioural test matrix — every row is an automated test

| Scenario | Expected |
|---|---|
| Clean sequence, no injection | No alert. Contributes to FAR measurement. |
| Temperature spike (all severity bands) | `SPIKE`, `faulty_variable = temperature` |
| Pressure spike | detected, attributed to pressure |
| Humidity spike | detected, attributed to humidity |
| Frozen value ≥ N intervals | `FROZEN`, maintenance recommendation raised |
| Gradual drift | `DRIFT`, degradation risk rises, drift slope CI excludes zero |
| Calibration step offset | `CALIBRATION_OFFSET`, not `SPIKE` |
| Missing block | `MISSING` |
| All variables absent | `COMMUNICATION`, not three separate alerts |
| Multivariate inconsistency, all values in range | `MULTIVARIATE_INCONSISTENCY` |
| **`Td > T` injected** | Layer-0 hard flag, score 1.0, no ML needed |
| **Persistent genuine extreme (real heatwave from history)** | **NOT flagged.** Counted in EEPR. |
| **Real cyclone pressure drop from history** | **NOT flagged** |
| Low-confidence correction case | routed to manual review, **not** auto-corrected |
| Sensor recovers after fault window | health recovers, alert closes |
| Duplicate timestamp | rejected at ingestion |
| Out-of-order timestamp | rejected or explicitly reordered, never silently accepted |
| Extreme value at exact physical bound | boundary handled without off-by-one |
| Empty / single-observation station | no crash, degrades gracefully |
| WebSocket client disconnects mid-stream | server survives, no leak |

### 16.2 Property-based tests (`hypothesis`)

- For any generated series: `Td ≤ T` always holds.
- For any feature row at time `t`: computable from data `≤ t` (no leakage).
- For any fused score: `F ∈ [0,1]`, and channel contributions sum to 1.
- For any correction: raw value in the database is unchanged.
- For any seed: generator and FaultLab output is byte-identical across runs.

### 16.3 Regression gates in CI

- **False-alarm regression test:** a fixed clean fixture must produce ≤ K alerts. If a change raises it, CI fails. This is the guard against "we improved recall" silently meaning "we now alarm constantly."
- **EEPR regression test:** the real-extreme fixture must stay unflagged.
- Coverage floor: **90% on `backend/app/engine/`**, 70% elsewhere. `physics.py` is 100% or the build fails.
- Full gate: `make ci` = `ruff check` → `ruff format --check` → `mypy backend/app/engine` → `pytest -q` → `npm run lint` → `npm run build` → `docker compose build`.

---

## 17. PHASE PLAN — 21 days to a working prototype

Today is **30 August 2026**. Internal hackathon: **20 September 2026**. Day 1 = 31 August.

### 17.1 Scope discipline — MVP vs post-internal

| MVP (must exist by Day 18) | Post-internal / SIH nationals |
|---|---|
| Real dataset vendored + dataset card | GRU/LSTM autoencoder (gated on beating LightGBM) |
| FaultLab, 9 fault types, 3 sealed suites | Active learning from feedback labels |
| Layer 0 QC + physics module | Reanalysis corroboration channel (§10.6) |
| All five evidence channels | Adaptive per-station model refresh |
| Learned fusion + isotonic calibration | Multi-station spatial channel (only if FAR improves) |
| **Extreme-event guard** | MLflow / full experiment tracking |
| Root cause + faulty-variable attribution | Message broker + horizontal inference workers |
| Sensor health + Theil–Sen drift | Advanced correction ensemble |
| Confidence-gated correction | Edge/TinyML slide (never a build) |
| Exact XAI decomposition + narrative | |
| Real-time simulator + WebSocket | |
| 5-page dashboard | |
| Full benchmark suite + generated report | |
| Docker one-command deploy | |

### 17.2 Day-by-day

| Days | Phase | Work | Exit gate (must exit 0) |
|---|---|---|---|
| **1–2** | **P0 · Foundation** | Bootstrap (§0). Repo, `uv`, ruff/mypy/pre-commit, CI skeleton, DB models, Alembic, Docker skeleton. **Freeze the API contract and publish OpenAPI + mock server (Day 2 — hard deadline).** | `make ci` green on an empty-but-wired repo; OpenAPI schema published; mock server responds |
| **2–3** | **P1 · Data** | Acquire from Meteostat + ISD. Vendor to Parquet, manifest, checksums. `data:explore-data` profile. Dataset card. Physics module + property tests. Synthetic generator. | `make data-verify` · `pytest tests/property -q` · profile committed |
| **3–5** | **P2 · FaultLab** | 9 injectors, severity bands, YAML scenarios, label emission, dev/val/test suites, **seal test/ and commit its hash** | `make faultlab-verify` |
| **4–7** | **P3 · Features + Baselines** | Polars feature library, leakage test. Then the **baseline ladder first** (threshold, z-score, IQR, rolling MAD) and the evaluation harness. **Build the harness before the fancy models** — you cannot tell if a model helps without it. | `make bench-baselines` produces a populated results JSON |
| **6–9** | **P4 · Channels** | A, B, C, D, E. Channel D (coherence) gets the most care — it is the differentiator. | `pytest tests/unit/channels -q` · each channel benchmarked individually |
| **9–11** | **P5 · Fusion + Guard** | Fixed-weight and learned fusion, isotonic calibration, **extreme-event guard**, ablation runs, exact XAI decomposition + narrative generator | `make bench-ablation` · ablation table populated |
| **11–13** | **P6 · Diagnostics** | Root cause (rule tree), faulty-variable attribution, health index, Theil–Sen drift, trust score, correction ensemble + confidence gate + correction benchmark | `pytest tests/integration -q` · correction benchmark beats ≥3 named baselines |
| **8–16** | **P7 · Backend service** *(parallel from Day 8)* | Real endpoints replacing the mock, ingestion pipeline, inference service, alerting, stream simulator, WebSocket | `pytest tests/integration/api -q` · Playwright smoke passes against live backend |
| **8–18** | **P8 · Frontend** *(parallel, starts on the mock)* | 5 pages, live chart, offline map, XAI panel, FaultLab panel, correction diff | `npm run build` · Playwright: inject fault → alert appears with XAI |
| **17–18** | **P9 · Benchmark + package** | **Open the sealed test suite. Run the full benchmark ONCE.** Generate `BENCHMARKS.md` + figures. Docker compose end-to-end. README. | `docker compose up --build` then health checks pass on a **clean clone with no network** |
| **19** | **P10 · Freeze** | **FEATURE FREEZE.** Bugfixes only. Deck built from generated numbers (`pptx` skill). Demo rehearsal ×3. Record backup video. Judge Q&A drill. | Full demo runs end-to-end 3× consecutively without intervention |
| **20** | **Buffer** | Reserved for the thing that goes wrong. It will. | — |

**If you are behind on Day 12**, cut in this order: correction ensemble → root-cause Stage 2 → the health page → reanalysis channel. **Never** cut the extreme-event guard, the ablation table, or the FAR measurement — those are the three things that make this project distinctive.

---

## 18. TEAM DIVISION — designed for one algorithm-capable member

The partition below gives five people real, learnable, independently-verifiable ownership without any of them needing to touch the ML core.

| Role | Owns | Surface | First task |
|---|---|---|---|
| **ML Core** (Kaustav) | `backend/app/engine/**`, `benchmarks/**` | The algorithms and the evaluation harness | Physics module + generator + baseline ladder |
| **Backend / Data Eng** | `backend/app/api/**`, `db/`, `services/`, Alembic, Docker | FastAPI, schema, WebSocket, ingestion. Calls the engine, never edits it. | DB models + API contract + mock server (Day 2) |
| **Frontend A** | Command Centre, Health page, FaultLab panel, map, layout | Next.js, shadcn | Shell + station grid against the mock |
| **Frontend B** | Station Detail, Alert Investigation, all charts, XAI panel | Recharts, live stream buffer | Observed-vs-expected chart against mock fixtures |
| **Data / DevOps** | `data/**` acquisition scripts, manifest, CI, Docker Compose, offline packaging, demo environment | Scripted, verifiable, no ML | Meteostat + ISD pull + checksums (Day 2–3) |
| **QA / Docs / Demo** | `docs/**`, test matrix execution, benchmark transcription, deck, demo script, video, judge prep | Test matrix rows are literal task tickets | Test matrix (§16.1) as executable pytest stubs |

**Coordination rules:**
- Nothing merges to `main` with CI red. No exceptions, especially in the last week.
- The API contract changes only via a PR that regenerates the TypeScript types. If the contract must change after Day 2, it is announced in the team channel before the PR.
- **Only the QA/Docs owner** transcribes numbers into the deck, and only from the generated file (§14.6).
- Use `productivity:task-management` to maintain `TASKS.md`; every row of §16.1 and §17.2 is a ticket with an owner.
- Daily 15-minute standup; `docs/STATE.md` is read aloud. If a task has been in progress for two days, it gets re-scoped or reassigned.

---

## 19. THE FIVE-MINUTE DEMO

One station carries the narrative (`AWS-042`). Deterministic seed. Local only.

| Time | Action | The line you say |
|---|---|---|
| 0:00–0:30 | Command Centre, all green | "Automatic Weather Stations feed forecasting, agriculture advisories and disaster warning. When a sensor fails, the bad reading propagates downstream and nobody knows." |
| 0:30–1:00 | Live T/P/RH stream, trust 98 | "This is a live stream. Every observation is scored in real time." |
| 1:00–1:40 | **FaultLab → inject temperature spike.** Critical alert fires. | "Watch." |
| 1:40–2:40 | Open Alert Investigation. Score, confidence, XAI bars, narrative. | **"It didn't just see a big number. Humidity didn't move — so the physics says atmospheric water vapour would have had to triple in one minute. That's impossible. It's the temperature sensor, not the weather."** ← *this is the moment that wins* |
| 2:40–3:20 | Inject drift. Health falls, drift slope + CI, degradation risk HIGH, maintenance recommendation. | "This one is invisible to a threshold. It only shows up against the station's learned baseline." |
| 3:20–4:00 | Correction: raw preserved, corrected value, 90% PI, confidence. Then show a low-confidence case routed to manual review. | "We never overwrite the original, and we refuse to correct when we aren't sure." |
| 4:00–4:40 | **Replay a real recorded heatwave from the historical data.** No alert. Trust stays high. | "Same magnitude of deviation. Persistent, thermodynamically coherent, corroborated across variables. The system keeps it. **We are not detecting unusual weather — we are deciding whether the observation can be trusted.**" |
| 4:40–5:00 | Network view, benchmark table, scale + impact | Real numbers, from the generated file. |

**Demo rules:** no internet in the critical path · preload data and models · deterministic seed · one obvious INJECT button · a recorded backup video that plays if anything breaks · rehearse three consecutive clean runs on Day 19 · always state the operational consequence, never just the chart.

---

## 20. JUDGE Q&A — including the hard ones the blueprint didn't prepare for

| Question | Answer direction |
|---|---|
| Why not just fixed thresholds? | Thresholds cannot encode temporal, seasonal or multivariate structure. Our ladder shows exactly how much each addition buys — here is the table. |
| **Your faults are synthetic. How do you know it works on real ones?** | Three ways: magnitudes are parameterised from each station's real residual distribution; we validate against NOAA ISD's operational QC flags on real observations; and we measure false-alarm rate on unmodified real data and hand-audit the flags. |
| **How did you pick your threshold?** | On the validation suite. The test suite was hash-sealed on Day 5 and opened once. Here's the commit. |
| **What's your false-alarm rate in operation?** | X per station-day on clean held-out real data, at the operating point selected on validation. |
| What about genuine extreme weather? | That is the core of the design. Persistence, bounded trajectory and thermodynamic coherence preserve real events. We report Extreme Event Preservation Rate as a first-class metric, and we show a real recorded heatwave passing through unflagged. |
| **Does the complexity actually help?** | Ablation table. We measured each channel's contribution and dropped what didn't earn its place. |
| **What if a slow drift is actually real climate signal?** | Drift is measured relative to the station's own recent baseline over hours-to-days, not decades, and is corroborated against the other two variables. We flag and recommend calibration; we never auto-correct a drift. |
| Can you trust the correction? | Only applied above a confidence gate, with a prediction interval whose empirical coverage we report. Raw data is immutable, every correction is audited with its model version, and low-confidence cases go to a human. |
| Why software only? | PS 26073 is a Software-category statement. The ingestion API is source-agnostic — an ESP32 or a real IMD AWS feeds the identical endpoint. Hardware is a deployment option, not an architectural dependency. |
| Can it scale? | Stateless inference, per-station models loaded from a registry, containerised. The scale-up path is a broker plus horizontal workers plus a hypertable — but at network scale we'd validate the FAR again before claiming it. |
| Why should IMD trust a student project? | We don't ask them to trust it — we ask them to read the evaluation protocol. Chronological splits, sealed test set, external real labels, ablations, and every number traceable to a committed JSON with its git SHA. |
| What would you do with three more months? | Sequence models gated on measured improvement, active learning from operator feedback, network-level cross-validation, and a shadow-mode deployment against a real IMD feed before anything touches production data. |

### 20.1 What you will explicitly NOT claim

Rehearse these refusals — knowing what you *don't* claim reads as competence, not weakness.

- Not "WMO-compliant" — *aligned with WMO-No.8 QC principles*.
- Not a predicted failure date — *time-to-threshold under a linear-continuation assumption, with a confidence interval*.
- Not "99% accurate" — severity-stratified metrics on a sealed test set.
- Not a scientific standard — trust score is a *product-level reliability index*.
- Not "validated on real faults at scale" — validated against synthetic faults parameterised from real data, plus an external real-label QC subset.
- Not "detects all anomalies" — measured recall per severity band, with the mild band honestly reported.

---

## 21. RISK REGISTER

| Risk | P | Impact | Mitigation | Trigger to act |
|---|---|---|---|---|
| Dataset download fails / rate-limited | M | High | Synthetic generator fallback; vendor early on Day 2; commit demo Parquet | Day 3 with no data |
| Map tiles blank on venue wifi | **H** | **Demo-fatal** | Local GeoJSON/TopoJSON, no CDN | Decide Day 8 |
| Live chart stutters under stream | M | High | Windowed buffer, throttle, uPlot fallback | Test Day 15 |
| Deep model doesn't beat LightGBM | H | Low | Don't ship it; report the negative result — it's a strong answer | Day 16 decision point |
| FAR unacceptably high | M | High | Operating point chosen on val for a FAR budget; guard tuning; channel ablation | Day 11 |
| Extreme guard suppresses real faults | M | High | Report recall *and* EEPR together in every ablation row | Day 11 |
| Docker fails on a teammate's laptop | H | Medium | Also ship `make dev` non-Docker path; test on all 6 laptops by Day 17 | Day 17 |
| Integration hell in final week | **H** | **High** | Day-2 contract freeze + generated types + mock server + continuous Playwright smoke | If frontend and backend haven't talked by Day 12 |
| Teammate blocked / drops | M | Medium | Independent surfaces, ticketed tasks, everything reassignable | Two days no progress |
| Placeholder number reaches the deck | M | **Fatal to credibility** | §14.6 provenance rule + CI grep | Continuous |
| Scope creep back toward the 8-sensor plan | **H** | High | §2 is the contract; changes need an ADR | Any PR touching a 4th variable |
| Overfitting to the test suite | M | High | Suite hash-sealed Day 5, opened once at Day 17 | Any early access |

---

## 22. SKILLS AND PLUGINS — when to invoke what

| Phase | Invoke | For |
|---|---|---|
| P0 | `engineering:architecture` | ADRs for stack, DB, fusion approach |
| P0 | `engineering:testing-strategy` | `docs/TEST_PLAN.md`, coverage targets, gate design |
| P1 | `data:explore-data` | Raw dataset profiling → `DATA_PROFILE.md` |
| P3–P5 | `data:statistical-analysis` | Residual distributions, calibration curves, significance of ablation deltas |
| P5, P9 | `data:create-viz` / `data:data-visualization` | Benchmark figures, PR curves, calibration plots, ablation chart |
| P8 | `frontend-design` | Dashboard visual identity (brief in §15.4) |
| P8 | `design:ux-copy`, `design:accessibility-review` | Alert/empty-state copy; colour-blind-safe status palette |
| P8 | `web-artifacts-builder` | Fast throwaway dashboard prototype to settle layout before committing Next.js code |
| Every phase end | `engineering:code-review` | Security, correctness, N+1 queries, error handling |
| On 2nd repair failure | `engineering:debug` | Structured isolation before the 3rd attempt |
| P9 | `engineering:documentation` | README, runbook, API docs |
| P9 | `data:build-dashboard` | Optional standalone HTML benchmark report to hand judges |
| P10 | `pptx` + `theme-factory` | The 10-slide deck |
| P10 | `docx` / `pdf` | Technical report / SIH submission document |
| P10 | `xlsx` | Benchmark results workbook |
| P10 | `canvas-design` | Architecture poster for the booth |
| Ongoing | `productivity:task-management` | `TASKS.md` across six people |
| Ongoing | `skill-creator` | A project-local skill encoding SkyGuard conventions so every session starts consistent |

---

## 23. THE TEN-SLIDE DECK

| # | Content | Note |
|---|---|---|
| 1 | SkyGuard AI + the one-line problem | |
| 2 | The AWS data-reliability problem, with a real example from your own dataset | use a real flagged observation, not a cartoon |
| 3 | Why fixed-threshold QC fails — with your measured baseline numbers | |
| 4 | The solution: Detect · Explain · Predict · Repair | |
| 5 | Architecture | |
| 6 | **Hybrid evidence + the vapour-pressure insight + extreme-event preservation** | the technical centrepiece; spend time here |
| 7 | FaultLab, XAI, confidence-gated self-healing | |
| 8 | **Live demo** | |
| 9 | **Benchmarks: baseline ladder + ablation + FAR + EEPR**, all from the generated file | |
| 10 | Impact, scalability, roadmap, honest limitations | naming limitations here is a strength |

---

## 24. DEFINITION OF DONE

The project is done when **all** of the following are true and demonstrable on a clean clone with the network disabled:

- [ ] `git clone && make setup && make data && docker compose up --build` produces a working system with zero manual steps
- [ ] `make ci` exits 0: ruff, mypy on engine, pytest, frontend build, docker build
- [ ] Every row of the §16.1 test matrix is an automated test and passes
- [ ] Property tests pass for physics invariants, causality, and seed determinism
- [ ] `docs/BENCHMARKS.md` is generated and contains the full baseline ladder, the ablation table, severity-stratified metrics, FAR per station-day, EEPR, correction comparison with PI coverage, and latency/throughput with the hardware stated
- [ ] The sealed test suite hash matches its Day-5 commitment and the run log shows it was opened once
- [ ] No number appears in any document that isn't traceable to `benchmarks/results/*.json`
- [ ] Raw observations are provably immutable; every correction has an audit row with model version
- [ ] A real historical extreme event replays through the system without being flagged
- [ ] The five-minute demo runs three times consecutively without intervention, offline
- [ ] Backup demo video recorded
- [ ] `docs/STATE.md` shows every phase green; `docs/BLOCKERS.md` is empty or all entries resolved
- [ ] Deck, technical report, and README all built from generated numbers

---

## 25. THE ONE THING TO REMEMBER

Every other team at this problem statement will build an anomaly detector. The thing that makes SkyGuard different fits in one sentence, and it should be the last thing you say to a judge:

> **"We are not trying to detect unusual weather. We are trying to determine whether the weather observation itself can be trusted — and the physics of water vapour lets us tell those two things apart."**

Everything in this roadmap exists to make that sentence true, measured, and demonstrable.
