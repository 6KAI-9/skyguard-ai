# DECISIONS — append-only ADR log

One paragraph per entry. Every dependency added and every algorithm chosen over an alternative
gets a record here. Never edit or delete a past entry — supersede it with a new one and
cross-reference.

---

## ADR-0001 — Adopt `docs/ROADMAP.md` as the build contract, distill `CLAUDE.md` from it

**Date:** 2026-08-29 (Day 0)

**Decision:** `docs/ROADMAP.md` (91 KB, 25 sections) is the single source of truth for scope,
architecture, evaluation protocol, and phase plan. It already resolves a conflict between two
prior source documents (a 62-point SkyGuard blueprint and a maximalist "Principal Meteorological
Systems Architect" prompt) — see ROADMAP.md §2 for the full reconciliation table. `CLAUDE.md` at
the repo root is a short distillation of ROADMAP.md §1, §2, and §16 (commands, conventions,
invariants) so the operating rules load into every session's context without the full 91 KB.

**Alternatives considered:** Keep the full roadmap as `CLAUDE.md` directly. Rejected per the
roadmap's own §0.2 — it specifies `CLAUDE.md` as a *distilled* file, and loading 91 KB into
every session context is wasteful and buries the invariants that actually need to be top of
mind.

**Consequence:** `CLAUDE.md` and `docs/ROADMAP.md` can drift. If they disagree, `ROADMAP.md`
wins and `CLAUDE.md` gets fixed to match.

---

## ADR-0002 — §0.4 ground-truth check: PS 26073 text vs ROADMAP.md §2

**Date:** 2026-08-29 (Day 0)

**Decision:** Proceed with `docs/ROADMAP.md` §2's scope resolution unchanged — no contradiction
found between the compiled official-PS text (`docs/PROBLEM_STATEMENT.md`) and the roadmap.

**Findings:**
- The official PS specifies exactly **T, P, RH** as the three input parameters — directly
  confirms the roadmap's §2 cut from 8 sensors to 3 + derived. No 4th measured variable is
  required or implied.
- Official deliverables (real-time alerts, confidence scores, root-cause classification,
  dashboard, sensor health status, optional corrected estimates) map 1:1 onto the architecture
  already planned in §5 and §12–13. Nothing in the official list requires hardware/edge — the
  Software-category, no-ESP32 decision holds.
- **New information not previously in the roadmap: judge evaluation weights.** Innovation &
  Novelty is the single highest-weighted criterion (25%), ahead of Detection Accuracy (20%).
  This supports leading the pitch with the vapour-pressure/thermodynamic-coherence
  differentiator (§10.4, §25) exactly as §19/§23 already plan.
- **Gap: "Energy Efficiency" is a scored criterion (5%) and the roadmap never mentions it.** No
  architecture change needed — CPU-only LightGBM instead of a GPU deep model is already the more
  energy-efficient choice — but the deck (§23) and demo script (§19) should say this explicitly
  as an evaluated point, not leave it implicit. Added as a follow-up for the QA/Docs owner
  (§18) when building slide 6/9.

**Caveat:** the official `sih.gov.in` portal returned `403` to an unauthenticated fetch (full PS
detail requires a registered team login). The text above is compiled from two independent
third-party mirrors, not fetched verbatim from `sih.gov.in` itself. Low risk — both mirrors agree
— but flagged per §0.4's instruction not to proceed on assumption. Re-verify from the team's own
sih.gov.in login when convenient; if it diverges, this ADR gets superseded.

---

## ADR-0003 — PROBLEM_STATEMENT.md replaced with verbatim official text; three findings

**Date:** 2026-08-29 (Day 0)

**Decision:** `docs/PROBLEM_STATEMENT.md` now holds the verbatim official SIH26073 text
(supplied by the team from their sih.gov.in login), replacing the third-party-mirror-compiled
version from ADR-0002. The mirror text turns out to have been accurate on every substantive
point — no scope contradiction, same evaluation weights. This ADR records what's genuinely new
in the verbatim text and what it means for the build. No part of ROADMAP.md §2's core scope
resolution changes.

**Finding 1 — the project name isn't a coincidence.** The official PS itself supplies, under
"Description → Title," the exact string *"SkyGuard AI: Intelligent Real-Time Anomaly Detection
System for..."*. The roadmap's project name was the sponsor's own suggested title. Worth saying
in the deck opener — it signals the team read the PS closely, not that they picked a name.

**Finding 2 — "Suggested Technologies" lists SHAP/LIME as Preferable and ESP32 Edge AI as
suggested (neither is mandatory).** This confirms two existing decisions rather than changing
them: (a) the heavy investment in exact-decomposition + TreeSHAP explainability (§11.3) is
squarely on-target — SHAP is the sponsor's own preferred XAI approach, not just a good idea; (b)
ROADMAP.md §2's call to keep ESP32/Edge AI out of the core deliverable and demote it to a
"future scope" slide still holds — it's listed as suggested, not required, and the category is
Software. No change needed, but the future-scope slide should now cite this line directly
("the PS itself suggests edge deployment — here's why we scoped it as a roadmap item") rather
than pre-empting an unasked question.

**Finding 3 — the PS's own worked example is a spatial/network scenario, not a single-station
one.** *"...while neighboring stations show normal conditions... analyze temporal **and
spatial** consistency..."* ROADMAP.md §2 demoted spatial IDW/kriging to a P3 stretch and
reframed it as reanalysis corroboration (§10.6) instead — technically sound, since Indian AWS
spacing (100–400 km) makes IDW noisy, and that reasoning is unchanged. But the sponsor's own
canonical example is framed around comparing a station to its neighbors, so the demo and deck
should visibly answer it. **Recommendation (not yet actioned — needs a team decision, not a
unilateral scope change):** add a lightweight *network consistency* view to the dashboard using
the 8–15 vendored stations already planned in §6.2 — even a simple same-timestamp z-score
comparison across stations, well short of full IDW/kriging — so the demo can narrate "AWS-042
spikes, its physical neighbors are normal, here's the network view" directly against the PS's
own scenario. This does not require a new measured variable or contradict the §2 IDW decision;
it's a presentation-layer view over data the plan already vendors. Left for whoever owns
`docs/STATE.md` next to accept, defer to P3, or reject — not committed to the phase plan by this
ADR alone.

**Minor note:** the background text's additional fault causes (power fluctuations, data
corruption) map cleanly onto the existing 9-type FaultLab taxonomy (§9.1) — power fluctuations →
`COMMUNICATION`/`MISSING`, data corruption → `NOISE`/`SPIKE`/`DROP`. No new fault type needed.

---

## ADR-0004 — Ratify the ROADMAP §7 technology stack; defer three genuinely open choices

**Date:** 2026-08-30 (pre-Day-1; Day 1 = 31 Aug per §17.2)

**Decision:** The per-layer stack in `docs/ROADMAP.md` §7 is adopted as specified and is now
binding: Python 3.12 with `uv`, FastAPI + Pydantic v2, Polars (Pandas only at library boundaries),
scikit-learn, LightGBM per station per variable, PostgreSQL 16 + TimescaleDB with a SQLite fallback,
SQLAlchemy 2.0 async + Alembic, native FastAPI WebSockets with in-process asyncio pub/sub,
Next.js 15 + TypeScript strict + Tailwind v4 + shadcn/ui, pytest + pytest-asyncio + hypothesis,
Vitest + Playwright, ruff + mypy `--strict` on `engine/` only, GitHub Actions, Docker Compose, and
JSON run manifests in `benchmarks/results/` in place of MLflow. §7 already carries the justification
for each choice against its obvious alternative; this ADR does not restate it. **Any deviation from
§7 requires a new ADR that supersedes this one for that layer** — including adding a library §7 does
not name.

**Three choices §7 deliberately leaves open, decided here as deferrals rather than picks:**

- **PyOD / ECOD as a second opinion to Isolation Forest.** Not a P0 dependency. It enters
  `pyproject.toml` only if and when it earns a row in the ablation table at P4. Adding it now would
  put a dependency in the lockfile that nothing justifies, which §1.1 forbids.
- **uPlot for the live chart.** Recharts is the default. uPlot is adopted only after the live stream
  is *measured* dropping frames at demo rate — §15.3 sets that test for Day 15. Switching on
  suspicion rather than measurement is how a working chart gets replaced with a broken one on Day 16.
- **Map rendering — MapLibre with local assets vs. a committed India TopoJSON with D3 /
  `react-simple-maps`.** Deferred to Day 8 as §15.3 instructs, but the *constraint* is decided now
  and is not deferrable: **no hosted tile CDN, in either option.** The venue-wifi failure mode is
  the risk; which offline renderer wins is a taste call for the frontend owner.

**Alternatives considered:** Re-derive the stack from scratch at P0. Rejected — §7 already argues
each layer against its alternative, and a six-person team with 21 days cannot afford to relitigate
settled choices. The useful work at P0 is not re-choosing, it is naming what §7 left open so those
gaps do not get filled silently by whoever writes the first import.

**Consequence:** `pyproject.toml` at P0 carries only what P0 through P3 actually need. Every later
dependency arrives with a one-line justification in this file (§1.1). The three deferred items each
have a named decision point (P4, Day 15, Day 8) rather than drifting to Day 19.

---

## ADR-0005 — Persistence: dual-target Postgres/TimescaleDB and SQLite, with an append-only raw table

**Date:** 2026-08-30 (pre-Day-1)

**Decision:** Two supported database targets behind one `DATABASE_URL`. **PostgreSQL 16 +
TimescaleDB** is the demo and compose target — hypertables and continuous aggregates are the correct
answer for time-series and they demo well. **SQLite + WAL via `aiosqlite`** is the test-suite and
local-dev target, so the gate stays fast and no teammate needs Docker running to work. Timescale-
specific DDL (`create_hypertable`, compression policies, continuous aggregates) is isolated in
conditional Alembic migrations that no-op on SQLite; no application code branches on the backend.

**The schema invariant, which is not negotiable:** the raw observation table is **append-only and
never updated**. Corrections live in a separate `corrections` table holding a foreign key to the raw
row, the proposed value, the method, the model version, the confidence, the prediction interval, and
the human decision if one was made. The same rule covers QC flags and inference verdicts — derived
state is written alongside the raw row, never over it.

**Alternatives considered:**
- *SQLite only.* Simpler, one target, no compose service that can fail live. Rejected — the
  time-series story is a real part of the pitch, and "we used SQLite" invites the scaling question
  with no good answer.
- *Postgres only.* Honest, but it puts Docker in the critical path of every unit test and every
  teammate's first hour on the project. The gate must stay fast or it gets bypassed.
- *Mutable raw table with an audit column.* Rejected outright. It answers the judge question "can we
  trust your correction?" with "trust us," and it makes the PROP-04 immutability property
  unenforceable at the storage layer, where it actually needs to hold.

**Consequence:** Every migration must be tested against both targets — that is real recurring cost,
and it is accepted as the price of a fast gate. A conditional migration that is only ever exercised
on one backend is a latent Day-17 failure, so CI runs the migration suite against both. The
append-only rule makes the raw table monotonically growing; at the vendored data volume this is not
a concern, and saying so is a better answer than pretending we optimised for it.

---

## ADR-0006 — Fusion: learned logistic primary, fixed-weight reported alongside, guard as a post-fusion gate

**Date:** 2026-08-30 (pre-Day-1)

**Decision:** Adopt ROADMAP §11 as specified, with the primary path being **learned logistic fusion**
over the five channel scores, fitted on the val FaultLab labels, then **isotonic-calibrated on val**.
The **fixed-weight variant of §11.1 ships alongside it, not instead of it** — both are reported in
the ablation table and the numbers pick which one leads the deck. The **Extreme-Event Guard** is a
post-fusion multiplicative gate that only ever *reduces* the score, never raises it; its strength
parameter is tuned on val to maximise EEPR subject to a recall floor on the fault suite, and both
sides of that trade are reported. **Explainability is the exact linear decomposition** of channel
contributions — the fusion is linear in five bounded scores, so contributions are exact,
deterministic, and free — with TreeSHAP on the LightGBM temporal model as the second layer telling
us which *features* drove the residual.

**Alternatives considered:**
- *Fixed weights only.* Maximally transparent and it is the blueprint's starting point. Rejected as
  the primary because the weights are guessed; a logistic fit over the same five inputs is exactly as
  interpretable and learns them from evidence. Kept as a reported variant precisely because "we
  guessed" vs "we fitted" is a comparison worth showing rather than asserting.
- *A non-linear fusion (gradient boosting over the five channel scores).* Rejected. It would likely
  gain a little on the sealed set and would cost the exact decomposition, which is the XAI story and
  the thing that makes the narrative paragraph generable rather than hardcoded. Trading exact
  explainability for a marginal metric gain is the wrong trade for this project's judging criteria.
- *KernelSHAP over the whole pipeline.* Explicitly rejected per §11.3 — slow, approximate, and it
  produces nothing the linear decomposition does not already give exactly. Reach for SHAP only where
  it is exact, which is TreeSHAP on trees.
- *An additive guard (subtract a penalty) or a hard veto.* Rejected. Multiplicative keeps the score
  bounded in `[0,1]` without clamping, which is what PROP-03 asserts, and a hard veto would let a
  single mis-fired guard silence a genuine fault with no gradation.

**Consequence:** The fusion is fitted on synthetic labels, so its generalisation to unseen real fault
modes is **not** established by the sealed-test number alone. That is stated plainly in the deck and
is exactly why the NOAA ISD QC-flag validation (§14.4) is mandatory rather than optional — it is the
answer to the strongest question a knowledgeable judge can ask. The guard also introduces a real
failure mode we must measure, not assume away: a guard that preserves extremes by going blind to
faults is worthless, which is what the ablation row and the paired FAR/EEPR regression gates
(`docs/TEST_PLAN.md` §7) exist to catch.

---

## ADR-0007 — Test harness shape, gate ordering, and how the number-provenance check avoids false positives

**Date:** 2026-08-30 (pre-Day-1)

**Decision:** `docs/TEST_PLAN.md` and `docs/TESTING_MATRIX.md` are created at §0.3, before any
scaffolding, and encode the following decisions that ROADMAP §16 left to implementation:

- **Four backend suites** — `unit/`, `property/`, `integration/`, `regression/` — split by resource
  cost, not by feature area, so the fast majority can run on every save.
- **Coverage floors are written in exactly one place**, `pyproject.toml` under `[tool.coverage]`.
  Documentation points at that file rather than restating the numbers, so the two cannot drift.
- **Pytest is deliberately excluded from pre-commit**, which runs only ruff and mypy on `engine/`.
  A commit hook slow enough to be annoying gets bypassed with `--no-verify`, and §1.1 forbids that;
  the way to keep the rule followed is to keep the hook fast.
- **The false-alarm ceiling `K` lives in `benchmarks/thresholds.json`**, not inline in the test, and
  is populated once from a measured baseline at P5. Until then the FAR regression test asserts only
  that the path runs. Raising `K` later requires an ADR.
- **The §14.6 number-provenance check operates on an explicit-allow basis.** A naive grep for numeric
  patterns in `docs/` also fires on coverage floors, display-band edges, and section references —
  and a check that cries wolf gets disabled, which would defeat the entire purpose. So: files with a
  `GENERATED — DO NOT EDIT` header are skipped wholesale; everywhere else a numeric literal must sit
  on a line carrying an inline `<!-- threshold: <reason> -->` marker or the build fails. The marker
  is valid **only** for configured values we chose, never for a measured result. Where a document can
  simply point at the config file holding the number instead of restating it, that is preferred over
  the marker.

**Alternatives considered:**
- *Write the test plan after the first modules exist.* Rejected by §0.3 and on the merits — a harness
  designed after the code measures whatever the code happens to do.
- *A blocklist-based provenance grep with regex exceptions.* Rejected. Exceptions accumulate silently
  and nobody reviews them; an explicit per-line marker is visible in the diff and forces the author
  to state which class the number belongs to.
- *Put pytest in pre-commit for safety.* Rejected as above — it converts a followed rule into a
  bypassed one.

**Consequence:** Two more documents to keep current, and `docs/TESTING_MATRIX.md` in particular is
worthless the moment it stops matching reality — it is a ledger, and a stale ledger is worse than
none. Its status column is updated in the same commit as the test it tracks, the same discipline
`docs/STATE.md` already requires. The provenance marker adds a small authoring burden to every
document containing a number, which is the intended cost: it makes the placeholder-number failure
mode structurally impossible rather than a thing we have to remember.

---

## ADR-0008 — Accept a lightweight network-consistency view into P8; actions ADR-0003 finding 3

**Date:** 2026-08-30 (pre-Day-1)

**Decision:** Accepted by the team. A **network-consistency panel** ships as part of the P8 dashboard:
a same-timestamp cross-station comparison over the stations §6.2 already vendors, rendering each
station's current deviation from the network's contemporaneous distribution as a robust z-score. It
is a **presentation-layer view over data the plan already has** — it is explicitly *not* spatial
interpolation, not a sixth evidence channel, and it does not feed the fusion. The anomaly score is
computed exactly as before; this panel only shows the operator what the neighbours were doing at the
same moment.

This closes the open item ADR-0003 finding 3 left for "whoever owns `docs/STATE.md` next."

**Why accepted rather than deferred or rejected.** The sponsor's own canonical example in the PS
text is framed spatially: *"...while neighboring stations show normal conditions... analyze temporal
**and spatial** consistency..."* ROADMAP §2's reasoning for cutting IDW/kriging stands unchanged —
100–400 km Indian AWS spacing makes interpolation genuinely noisy — but that argument is about
*inferring a value* at an unmeasured point, which is a much stronger claim than *displaying what the
neighbours read*. Rejecting the whole spatial dimension because interpolation is unreliable
overshoots. A judge who wrote or read that example will look for it, and "here is the network view"
is a better answer than a well-argued explanation of why we did not build one.

**Alternatives considered:**
- *Defer to a P3 stretch.* Rejected on §17.1's own logic — items on the cut list get cut, so
  deferring here is functionally a rejection with extra steps, taken without admitting it.
- *Reject and answer verbally in Q&A.* The §2 argument is sound and would survive the question. But
  it spends a prepared answer to avoid a panel that costs one aggregation query, and it leaves the
  demo unable to narrate the PS's own scenario at the moment it would land hardest.
- *Promote it to a full sixth evidence channel feeding the fusion.* Rejected firmly. That **is** the
  scope creep §2 cut and §21 flags as the top risk. It would need its own ablation row, its own
  validation that it reduces FAR, and it would put station-count coupling into the inference path.
  The panel is a view; it must not become a detector without a new ADR.

**Consequences and constraints this puts on other work:**
- **Day 2, hard.** The API contract freeze must include the endpoint that serves this
  (`GET /api/v1/stations/network-consistency`, time-window parameterised, returning per-station
  deviation at a timestamp). Adding it after the freeze defeats the point of freezing (§15.1).
- **Degrades gracefully.** With few stations reporting at a timestamp the z-score is meaningless.
  The panel must show "insufficient network coverage" rather than a confident number computed from
  two stations. This is a testable behaviour, not a nicety — it becomes a row in
  `docs/TESTING_MATRIX.md` when the endpoint is built.
- **Never conflated with the anomaly score in the UI.** §11.1 already forbids conflating the three
  existing numbers; this adds a fourth surface and the same rule applies. The panel is context, and
  the UI must not let it read as evidence that fed the verdict.
- **Honest framing in the deck.** We say "network context view," never "spatial anomaly detection."
  Claiming the latter for a z-score across widely spaced stations is exactly the kind of overclaim
  §20.1 exists to prevent.

---

## ADR-0009 — The dependency ledger: one line of justification per package

**Date:** 2026-08-30 (pre-Day-1)

**Status:** Living. Append a row here in the same commit that adds a dependency, never after.

**Context:** `CLAUDE.md` and ROADMAP §1.1 forbid adding a dependency without a one-line
justification in this file, and `pyproject.toml` has cited "ADR-0009" as the place that lives since
the toolchain commit. It did not exist. A rule that points at a missing document is not a rule, so
this ADR is both the ledger and the correction of that dangling reference.

**Decision:** Every runtime and development dependency is listed below with the single reason it is
present and the section that asks for it. A package with no row here is a bug; a row with no package
is a leftover. Removing a dependency means striking its row in the same commit.

### Runtime

| Package | Why it is here |
|---|---|
| `fastapi` | The API framework of §7. Its generated OpenAPI schema *is* the Day-2 contract deliverable, so the framework and the deliverable are the same choice. |
| `uvicorn[standard]` | ASGI server. `[standard]` is what brings the WebSocket implementation the live stream (§10, §15) needs; plain `uvicorn` cannot serve it. |
| `pydantic` | Validation at the boundary. The frozen contract is expressed as models, so the boundary and the contract cannot drift apart. |
| `pydantic-settings` | One typed settings object, so ADR-0005's single `DATABASE_URL` switch has exactly one reader. |
| `sqlalchemy[asyncio]` | Reaches both ADR-0005 targets behind one URL. `[asyncio]` is required by the async engine the request path uses. |
| `alembic` | The append-only guarantee is a database trigger, i.e. DDL, so it must be created by a migration rather than by ORM configuration. |
| `aiosqlite` | Async SQLite driver — the fast test path and the no-Docker path of ADR-0005. |
| `asyncpg` | Async PostgreSQL driver — the compose and demo path of ADR-0005. |
| `psycopg[binary]` | **Synchronous** PostgreSQL driver, for Alembic. Alembic migrates synchronously and `asyncpg` cannot serve it; a bare `postgresql://` URL resolves to `psycopg2`, which this project does not depend on. See the note below — this was a live defect, not a precaution. |
| `polars` | The feature library of §9. Chosen over Pandas in §7; Pandas appears only at boundaries. |
| `pyarrow` | Parquet is the vendored data format (§6), and Polars delegates Parquet I/O to it. |
| `numpy` | The numeric substrate under physics, features, and every channel. |
| `scikit-learn` | Isolation Forest (channel B), isotonic calibration (§10.7), and several of the named baselines the benchmark must beat. |
| `lightgbm` | The primary temporal model, locked by §2. The Windows build risk ADR-0004 flagged is retired — it installed clean. |
| `pyyaml` | FaultLab scenarios are YAML (§12), so scenario loading needs a parser. |
| `httpx` | The data-acquisition client (§6), and the transport the API tests drive the ASGI app through — `httpx.ASGITransport`, rather than starlette's `TestClient`, which now warns unless `httpx2` is installed and so fails under `filterwarnings = ["error"]`. |
| `meteostat` | Source 1 of the §6.1 acquisition ladder — hourly Indian station observations, no API key, free for non-commercial use (cited in `docs/DATASET_CARD.md`). Brings `pandas` transitively (its own return type); nothing in this project imports `pandas` directly — Polars converts at the acquisition boundary and nowhere else. |

### Development

| Package | Why it is here |
|---|---|
| `pytest` | The runner every gate in the Makefile invokes. |
| `pytest-asyncio` | The async engine and the WebSocket path cannot be tested without it; `asyncio_mode = "auto"` depends on it. |
| `pytest-cov` | Produces the coverage numbers the §16 floors are enforced against. |
| `hypothesis` | The property tests of §16 (`Td ≤ T`, no leakage, contributions sum to 1) are generative by nature. |
| `ruff` | Lint and format in one tool, per §7. |
| `mypy` | `--strict` on the engine, per §7. |
| `pre-commit` | Runs the gates before a commit exists rather than after, per ADR-0007. |
| `types-pyyaml` | `mypy --strict` cannot type-check YAML scenario loading without stubs. |

**On `psycopg[binary]` specifically — why this is a fix and not a nicety.** `Settings.sync_database_url`
derived the synchronous URL by deleting the async driver suffix, which turned
`postgresql+asyncpg://…` into `postgresql://…`. SQLAlchemy resolves that to psycopg2, which is not
installed, so `alembic upgrade head` inside the container would have raised `ModuleNotFoundError`
the first time anyone ran `docker compose up` — while the whole test suite stayed green, because the
suite runs on SQLite where the same deletion produces a correct URL. The translation is now an
explicit map that **raises on an async driver it has no sync counterpart for** rather than emitting a
URL that parses and then fails to import, and `backend/tests/unit/test_config.py` constructs a real
PostgreSQL engine to prove the driver resolves. psycopg 3 was chosen over psycopg2 because it ships
maintained binary wheels for both Linux and Windows, which matters for a six-laptop team where two
members are on Windows (§21's "Docker fails on a teammate's laptop" risk).

**Alternatives considered:**
- *Justify dependencies in `pyproject.toml` comments only.* That is where the pointer already was,
  and comments there cannot hold the psycopg reasoning above without becoming an essay in a config
  file. The ledger belongs with the other decisions.
- *Let `sync_database_url` pass unknown drivers through unchanged.* Rejected. That is precisely the
  behaviour that hid this defect: it produced a plausible URL and deferred the failure to runtime,
  in a container, at migration time.
- *Drop `asyncpg` and use psycopg 3 for both async and sync.* Genuinely tempting — one driver, one
  wheel, less to explain. Rejected for now because `asyncpg` is measurably the faster async driver
  and it is already locked and installed; revisit only if the double dependency causes real trouble,
  and record it here if so.

---

## ADR-0010 — The Day-2 API contract freeze: what was frozen, and what had to be invented

**Date:** 2026-08-30 (pre-Day-1, ahead of the Day-2 deadline)

**Decision:** ROADMAP §15.1's route table is implemented, published as a committed OpenAPI 3.1
document at `contracts/openapi.json`, and served by a fixture-backed mock. Drift is a build failure:
`make contract-verify` regenerates the schema from the live app and fails on any byte difference,
and it runs inside `make ci-python`.

**Why a committed artefact rather than a generated one.** A schema that exists only at runtime
cannot appear in a pull-request diff, and a change nobody can see is a change nobody reviews. The
committed file is what §8 wants `openapi-typescript` pointed at, and it makes "the contract moved"
a reviewable event rather than an archaeological finding. The check is byte equality rather than a
semantic diff: semantic comparison needs its own correctness argument, and the failure it would
forgive (a harmless reordering) costs one `make contract`, while the failure it might miss costs an
integration day.

### Five things the roadmap did not specify, decided here

§15.1 gives a route table and one worked payload. Building an executable contract from that required
choices it does not make. Each is called out rather than blended in, because each is now frozen:

1. **`GuardVerdict` has two members the roadmap never names.** §11.2 describes the extreme-event
   guard's `G` as a continuous gate and never enumerates discrete outcomes; §15.1's example shows
   only `SENSOR_FAULT`. `GENUINE_EXTREME` and `INDETERMINATE` are introduced because a frozen
   contract needs a closed set. `INDETERMINATE` exists so the guard is not forced into a binary call
   it cannot justify — the alternative is a verdict field that lies under uncertainty.
2. **`DEFAULT_MINIMUM_REPORTING_STATIONS = 5`** for ADR-0008's panel. This is a **judgement, not a
   measurement**, and it is deliberately a query parameter so it is visible in the API rather than
   buried in a constant. The reasoning: the z-score is median/MAD-based, and below a handful of
   stations the MAD is set by one or two of them. P8 may revise it against the vendored network
   (§6.2) — with an ADR, because it is now part of the frozen surface.
3. **`derived.saturation_vapour_pressure` added, optional.** §15.1's example shows only `dew_point`
   and `vapour_pressure`, but CLAUDE.md's locked scope names three derived quantities (Td, e, e_s)
   and §10.4's coherence narrative is written in terms of e against e_s. Optional, so §15.1's
   example still validates unchanged.
4. **Ingest answers `202`, not `201`.** The status code is frozen, so it is chosen now for the end
   state: ingest stays asynchronous when it is real, because a thousand-row batch is not a
   synchronous create. A client written against `201` today would have to change later.
5. **`MAX_BATCH_SIZE = 1000`.** Large enough to backfill, small enough that one request cannot
   monopolise the event loop. Reported in the rejection so a client is told the limit, not left to
   guess it.

### `/api/v1/health` is frozen on Day 2, though its implementation is P7

`docs/STATE.md` called the readiness view "P7 work", and `backend/tests/unit/test_main.py` asserted
`/api/v1/health` did **not** exist. §15.1's route table lists it. The freeze wins, on ADR-0008's own
logic: a route added after the freeze defeats the freeze. So the route exists now and reports
`ready: false` **truthfully** — the database and model registry genuinely are not wired — while the
real dependency checks remain P7.

That test was therefore changed, which §1.1 rightly makes uncomfortable. The distinction: it was not
weakened to make a build pass, it encoded "not built yet" as "must never exist", and the premise
changed by design. It now asserts the durable invariant instead — liveness and readiness are
separate routes that answer *differently*, which is stronger than what it checked before, and it is
backed by a behavioural test that both endpoints are hit and disagree.

### The contract is enforced by four tests, not by this document

- **Surface** (`test_contract_surface.py`) — every §15.1 route exists, and **nothing else** is served
  under `/api/v1`. An unfrozen endpoint is one a teammate will find, use, and lose on Day 17.
- **Payload** (`test_inference_schema.py`) — §15.1's worked example is transcribed verbatim and must
  validate and round-trip. The contract's own example is the acceptance test.
- **Invariants** — contributions sum to 1 (§11.3), severity agrees with its score's §11.1 band,
  timestamps are timezone-aware (§6.5), an applied correction carries its provenance and lies inside
  its own prediction interval. These are enforced in the schema, so a violating payload cannot be
  serialised at all.
- **Freeze** (`test_export_openapi.py`) — the committed document matches the live app.

**One near-miss worth recording.** The surface test originally enumerated `app.routes` looking for
`APIRoute` objects. On FastAPI 0.141 that returns **zero** routes — inclusion is deferred behind an
`_IncludedRouter` wrapper whose inner routes carry un-prefixed paths — so every assertion, being a
set difference against an empty set, passed vacuously while the app was in fact unmounted. The
lesson generalises beyond this file: a test whose expectations come from introspecting the framework
can fail open silently. The surface is now read from the published OpenAPI document, order-sensitive
behaviour is asserted by making real requests, and a `test_the_surface_test_can_actually_see_routes`
tripwire fails if the enumeration ever returns nothing again.

**Alternatives considered:**
- *Publish the schema without a verify gate.* This is the common version of "we froze the contract",
  and it is the one that silently thaws. Without a failing build, the first field added out of band
  is discovered by a teammate, not by CI.
- *Use `prism` as the mock server (§15.1 offers it or a FastAPI stub).* Rejected: `prism` is another
  runtime and another install for six laptops, and it can only serve what the schema declares. The
  FastAPI stub serves the same shapes, shares one source of truth with the real app, and lets the
  refusals (unknown station 404, sealed suites, naive timestamps) be exercised now rather than
  written twice.
- *Let the mock hold state so feedback and injections accumulate.* Rejected. Two teammates hitting
  one mock would get different answers, which is the single thing a contract mock must never do.
  Determinism is asserted: every GET is byte-identical across calls.

---

## ADR-0011 — The physics module: an enforced humidity floor, exact saturation, and a coverage gate that never worked

**Date:** 2026-08-30 (P1, ROADMAP §10.2)

**Context.** `backend/app/engine/physics.py` is the first engine module. Everything downstream —
the synthetic generator (§6.4), the feature library (§10.3), Channel D coherence (§10.4) — derives
its humidity physics from it, and §16.3 holds it to 100 per cent coverage. Three things had to be
decided that the roadmap does not specify.

### 1. The admissible humidity domain has a floor, and it is `1e-3` per cent

§10.1 writes the humidity range as `0 < RH <= 100`. That is a statement about meteorology. Read
literally as a float comparison it is not a usable precondition: `hypothesis` produced
`RH = 5e-324`, the smallest positive double, which satisfies `0 < RH` and then makes `RH/100`
underflow to exactly zero, so `ln(RH/100)` raised a bare `math domain error` naming neither the
module nor the offending value. `vapour_pressure` had the same problem one step later — `e_s * RH/100`
underflows to `0.0`, breaking the "vapour pressure is strictly positive" invariant.

**Decision:** `MIN_RELATIVE_HUMIDITY_PERCENT = 1e-3`, enforced in the shared guard.

**This is not a physical claim and must not be cited as one.** AWS humidity sensors resolve to about
0.1 per cent, and the driest surface air on record sits near 1 per cent, so the floor is three orders
of magnitude below anything an instrument can report and cannot reject a real observation. It marks
the point below which IEEE-754 doubles stop representing the intermediate quantities. A value beneath
it is a corrupt reading, and classifying corrupt readings is QC layer 0's job (flag `3`), not the
physics module's. `test_the_floor_is_far_below_any_instrument_resolution` fails if anyone raises it
into the range of real data.

**Rejected alternative:** reformulating as `ln(RH) - ln(100)` to dodge the underflow. It fixes
`dew_point` and does nothing for `vapour_pressure`, so the module would still have been total on
part of its declared domain only — a guard that is honest about the domain beats one that is clever
about half of it.

### 2. Saturation is answered from the algebra, not from a rounding of it

§10.2 states `Td <= T` "with equality iff RH = 100". In binary floating point the expression misses
in **both** directions: at `T = 40` it returns `40.000000000000007`, at `T = 1.275390625` (again
found by `hypothesis`) it returns `1.2753906249999998`.

The overshoot is the dangerous one. Layer-0 QC treats `Td > T` as **erroneous**, flag `3`, and drops
the observation from every rolling statistic — and fog and monsoon cloud hold RH at 100 for hours,
so one unit in the last place would condemn the most ordinary humid data in the record.

**Decision:** `dew_point` returns `t_celsius` exactly when `rh_percent == 100.0`, and passes every
other result through `min(..., t_celsius)`. The short-circuit is not a special case bolted on to
satisfy a test: the algebra proves the answer is exactly `T` there, so returning `T` is the *more*
correct value. The clamp remains for `RH = 99.99…`, where float error can still push a legitimately
sub-saturation value over the line. Neither can disguise a wrong formula — the unsaturated branch is
pinned by a hand-computed value and by the `e_s(Td) == e(T, RH)` round-trip.

### 3. `make cov-physics` could never have passed, and this is why it was found now

The recipe read `--cov=backend/app/engine/physics`. `--cov` accepts a directory, measured as a
filesystem tree, or an importable module name; it does **not** accept a path to a single file.
Neither that form nor `…/physics.py` collects anything, so the target reported `0%` against
`--cov-fail-under=100` — a gate that could not go green under any implementation.

It was invisible during P0 because there was no `physics.py` to measure, so "no data to report" and
"nothing exists yet" looked identical. The recipe now names the module as Python imports it,
`app.engine.physics`, resolvable through pytest's `pythonpath = ["backend"]`, and carries a comment
explaining why it differs from `cov-engine` directly above it, where the directory form is correct.

**Verified failing, not merely passing.** A deliberately uncovered four-line function was added to
`physics.py`; `make cov-physics` dropped to 86.49 per cent, exited 2, and named the uncovered lines.
Removing it returned the target to 100 per cent and exit 0. Per `docs/STATE.md`'s standing rule, a
gate only observed passing has not been observed working.

---

## ADR-0012 — The synthetic generator: mean-reverting pressure, IST as local solar time, structural clamps

**Date:** 2026-08-31 (P1, ROADMAP §6.4)

**Context.** `backend/app/engine/simulator/generator.py` is the guaranteed fallback (§1.1: never
block the build on network availability). §6.4 specifies it in prose rather than as exact
pseudocode for pressure and for "local solar time", and its own property test demands guarantees
("for any seed and any duration") that a literal reading of the prose cannot actually deliver.
Three deviations from the literal wording, each forced by that property test or by the absence of
a spec detail, are recorded here so a later reader does not "fix" them back to the literal reading
and reintroduce the defect the deviation exists to prevent.

### 1. Pressure's "slow synoptic random walk" is a mean-reverting AR(1) process, not an unbounded walk

§6.4 says "slow synoptic random walk". Its own property test requires `|dP/dt| < 10 hPa/h` to hold
**for any seed and any duration**. A true random walk has no long-run bound: over a long enough
duration, a large enough cumulative excursion is not merely possible under some seed, it is
eventually certain. The two requirements are incompatible as literally stated.

**Decision:** the "slow synoptic" component is a mean-reverting AR(1) process at `rho ~= 0.995`
hourly (~200-hour, ~8-day decorrelation time — the timescale real synoptic systems evolve on). On
the timescale of hours to days this is indistinguishable from a random walk, which is what makes it
read and feel "slow synoptic"; over a year it stays bounded near baseline, which a literal walk
cannot promise.

**The property is additionally enforced as a hard clamp** on the per-hour delta (9.5 hPa, strictly
under the 10 hPa/h bound), independent of the mean-reversion. This is deliberate belt-and-braces:
mean reversion makes a large step statistically improbable; a property test that hunts for the seed
that breaks a bound does not accept "improbable" as a proof, only "structurally impossible" does.

### 2. "Local solar time" is approximated as IST wall-clock time

§6.4 requires the S2 pressure tide and the diurnal temperature cycle to be phase-locked to local
solar time, which precisely requires latitude, longitude, and the equation of time. This project's
scope is Indian AWS stations (CLAUDE.md), and §6.5 already anchors every other timestamp convention
in the system to IST. The generator uses `units.DISPLAY_TIMEZONE` (`Asia/Kolkata`) as a stand-in.

**Why this is an acceptable approximation and not a shortcut being hidden:** IST is a single
fixed-offset zone covering roughly 68–97°E, so true solar time across that span differs from IST by
up to about plus or minus an hour depending on a station's exact longitude — smaller than the
diurnal temperature swing and comparable to but not dominant over the pressure tide's own timescale.
A fallback generator's job is physical plausibility for a detector to be tested against, not
astronomical precision; the real vendored dataset (§6.1) that eventually replaces this carries true
station coordinates and needs no such approximation.

### 3. Deterministic seeding uses SHA-256, not Python's `hash()`

Python's built-in `hash()` on strings is randomly salted per process unless `PYTHONHASHSEED` is
pinned. Using it to derive a per-station seed from `(seed, station_id)` would make "deterministic
under a seed" (§6.4's own requirement) true on one machine or one process and false on the next —
exactly the kind of environment-dependent flake §1.1's determinism requirements exist to rule out.
`derive_rng` mixes `seed` and `station_id` through `hashlib.sha256` instead, which is specified,
stable, and identical across processes and machines.

**A consequence worth stating explicitly:** the same `seed` handed to a batch fallback run covering
several stations does **not** give every station the same noise sequence — each station's stream is
derived from the pair, not from `seed` alone. This is deliberate: if it did, every fallback station
in one run would show byte-identical synthetic weather, which would itself be a detectable data
quality defect. `test_the_same_seed_with_different_stations_diverges` pins this.

### 4. Vapour pressure is generated in log-space, and `RH` is clamped

Not itself a deviation from §6.4 — the roadmap already specifies `e` as the primitive state — but
the *mechanism* is worth recording. The AR(1) state is `log(e)`, not `e` directly, so `e = exp(...)`
is strictly positive for any noise draw with no separate check needed; this is the same "guarantee
structurally, do not hope statistically" reasoning as the pressure clamp, applied to the `0 < RH`
half of the property test. `RH = 100*e/e_s(T)` is additionally clamped to
`[rh_min_percent, 100.0]`, with `rh_min_percent = 1.0` chosen — like `physics.
MIN_RELATIVE_HUMIDITY_PERCENT` in ADR-0011 — to sit comfortably above the numerical floor `physics.py`
enforces, so the generator can never itself produce the value that floor exists to reject.

---

## ADR-0013 — Acquisition: station selection by query not memory, three candidates excluded, the period, and an Alembic logging defect found along the way

**Date:** 2026-08-31 (P1, ROADMAP §6.1–§6.3)

**Context.** §6.1's Meteostat vendoring needed a concrete station list, a concrete period, and a
decision about three climate-relevant candidates that turned out not to have real-observation
hourly coverage. None of these are specified by the roadmap in enough detail to be mechanical, so
each is recorded here.

### 1. The station registry was built by querying Meteostat, not by typing WMO numbers from memory

§1.1 forbids hardcoding an expected value copied from a possibly-wrong source. The same discipline
applies to *identifiers*: rather than recalling WMO station numbers for target cities, each
candidate city's known coordinates were queried against `meteostat.stations.nearby()`, and the
returned station's name, elevation, and distance to the query point were checked against
`meteostat.stations.meta()` before it entered the registry. All nine resolved within roughly 7 km
of their named city. This is slower than typing nine numbers from memory and produces a registry
that is actually verified rather than merely plausible.

### 2. Three candidates — Jodhpur, Shimla, Guwahati — are excluded, not backfilled with model data

§6.2 asks for stations spanning "coastal humid, inland arid, high-altitude, monsoon-heavy."
Jodhpur (Thar desert, inland arid), Shimla (Himalayan hill station, high-altitude), and Guwahati
(Northeast India, the most extreme monsoon rainfall in the country) were the strongest candidates
for three of those four zones. `meteostat.stations.inventory()` showed none of the three has
real-observation hourly coverage on Meteostat's blended network (`dwd_mosmix`) spanning multiple
years — their only multi-year hourly option is `metno_forecast`, which is **numerical model
output**, not station observations. Two more arid alternates (Jaisalmer, Bhuj) and two more
high-rainfall alternates (Shillong, Cherrapunji) were checked and have the identical gap, which is
evidence this is a structural limitation of Meteostat's coverage for these regions rather than an
unlucky first pick.

**Decision:** exclude all three rather than silently accept model output as if it were observed
data. This project's premise is a trust layer over genuine sensor readings; quietly mixing model
reanalysis into a "real vendored dataset" would undermine the exact claim §14.4's real-label
validation exists to make. Nine stations still clear §6.2's 8–15 floor and still span three of the
four named zones (Srinagar covers high-altitude at 1664 m; Nagpur and Ahmedabad are the closest
available real-observation stand-ins for arid, semi-arid rather than true desert). The gap is
recorded in `docs/DATASET_CARD.md` rather than left for a reader to discover by noticing an absence.

### 3. The period is 2021-01-01 to 2024-12-31

Coverage on the blended provider begins 2018-01-28. The first roughly two and a half years were
skipped as a stabilisation margin — a newly onboarded blended pipeline is exactly where a lower,
still-improving completeness figure would live, and the four years chosen for the actual dataset
all measured effectively complete (`docs/DATA_PROFILE.md`, generated, has the exact per-station
figures). Four full calendar years span four monsoon cycles and end safely before this project's
"today" (`docs/STATE.md`).

### 4. Pressure is confirmed MSL two ways, not one

`docs/STATE.md`'s carried follow-up and §6.2 both require stating explicitly whether `pres` is
station-level or mean-sea-level. Meteostat's own documentation says MSL, and this is now confirmed
independently: Srinagar sits at 1664 m elevation, where the difference between station-level and
MSL pressure is on the order of 190–200 hPa at the standard ~12 hPa/100 m approximation, yet its
fetched values sit in the same roughly 990–1040 hPa band as the sea-level stations. A station-level
reading at that altitude would show roughly 840–880 hPa instead. The data itself, not only the
documentation, says MSL.

### 5. A real, previously-dormant logging defect, found while building this and fixed at its source

`backend/tests/unit/test_data_acquisition.py`'s fallback-logging test failed only when run after
`backend/tests/integration/test_schema_governance.py`, never in isolation. Cause:
`backend/alembic/env.py` called `logging.config.fileConfig()` with its default
`disable_existing_loggers=True`, which disables every logger already registered in the process
that `alembic.ini`'s `[loggers]` section does not name — under `pytest`, every test module (and
every logger a module creates at import time, such as `data_acquisition.py`'s) is imported during
collection, before a single test runs, so the *first* real migration in a session used to silently
disable every application logger for the rest of the process. `disable_existing_loggers=False`
closed half of it; the other half is that `fileConfig` also unconditionally replaces the root
logger's handler list regardless of that flag, which would have ejected `pytest`'s own log-capture
handler had the two ever raced. Fixed with the standard guard —
`if config.config_file_name is not None and not logging.getLogger().handlers:` — so Alembic only
configures logging when nothing already has (the real `alembic upgrade head` CLI, a genuinely fresh
process), and never inside an already-configured process such as `pytest` or the running
application. `backend/tests/integration/test_alembic_logging.py` runs a real migration and proves a
logger created beforehand survives it, both the `.disabled` flag and actual delivery through
`caplog`.

This was not this session's code to begin with — it predates P1 — and was found only because a
new module's logging assertion happened to be the first thing in the whole suite that checked
logger state after a migration ran.

---

## ADR-0014 — NOAA ISD: full ISD not ISD-Lite, SYNOP only, and what the real-label set actually contains

**Date:** 2026-09-02 (P1, ROADMAP §6.1 source 2, §14.4)

**Context.** §6.1 names source 2 "NOAA ISD / ISD-Lite" and says it must not be skipped, because it
"ships per-observation QC flags" — the real-labelled validation set §14.4 is built on, and the
prepared answer to "your faults are synthetic, so how do you know it works?". Turning that one
table row into a working acquisition required five decisions the roadmap does not make, each
settled against NOAA's published specification or against the bytes themselves rather than by
assumption.

### 1. Full ISD, not ISD-Lite — the two are not interchangeable for this purpose

ISD-Lite is a derived, fixed-width, hourly-resampled subset of ISD, and it **carries no quality
flags at all**. The per-observation quality codes live only in the full ISD mandatory data section,
where air temperature, dew point, and sea-level pressure each carry one. Since the flags are the
entire reason §6.1 calls this source strategically important, ISD-Lite would have delivered a
validation set with nothing to validate against. `scripts/isd_format.py` reads full ISD.

This also retires a small inaccuracy: `units.tenths_celsius_to_celsius` and `tenths_hpa_to_hpa`
were written during the §6.5 work with docstrings citing ISD-Lite as their consumer. Both products
use SCALING FACTOR 10, so the functions were right; only the citation needed correcting.

### 2. Field positions come from NOAA's specification, not from an example line

The *Federal Climate Complex Data Documentation for Integrated Surface Data* (NCEI) was read
directly, and its `POS:` table is the source for every offset: 88-92 air temperature, 93 its
quality code, 94-98 dew point, 99 its quality code, 100-104 sea-level pressure, 105 its quality
code, each at SCALING FACTOR 10, with `+9999` marking a missing signed field and `99999` a missing
pressure. The full quality-code domain (`0`-`7`, `9`, `A`, `C`, `I`, `M`, `P`, `R`, `U`) was
transcribed from the same document.

That mattered immediately. An earlier draft of the acceptance test modelled quality codes as
integers; seven of the sixteen documented codes are letters, so `int(code)` would have raised
part-way through a bulk file. Codes are now stored as the raw character NOAA wrote, losslessly, and
interpreted through `quality_of`.

### 3. `ISDQuality` is deliberately **not** `app.schemas.common.QCFlag`

The obvious move — reuse the project's existing QC enum — is the wrong one here, and the reason is
worth stating so it is not "tidied" later. `QCFlag` is SkyGuard's *own* Layer-0 verdict. §14.4's
entire value comes from comparing that verdict against NOAA's independent one. Giving both a single
type would assert by construction that "suspect" and `DOUBTFUL` mean the same thing, and make the
comparison circular. Two types, kept apart on purpose.

This is the mirror image of the `PressureReference` duplication `f322d39` fixed. The rule is not
"always reuse" or "always separate" — it is that one wire concept gets one type, and two
independent judgements are two concepts.

### 4. FM-12 (SYNOP) only, because the alternative is an 86-per-cent pressure-free dataset

Real files carry several report types per station-hour. New Delhi's 2022 file holds 20,006 records:
17,123 FM-15 (METAR, the aviation routine report) and 2,883 FM-12 (SYNOP, the fixed-land-station
surface observation). **Every one of those 17,123 METAR records carries a missing sea-level
pressure.** SkyGuard's premise is thermodynamic coherence between T, P and RH (§4, §10.4), so a
pressure-free record cannot exercise the detector §14.4 is validating; keeping METAR would have
produced a validation set that is 86 per cent unusable while looking six times larger.

FM-12 alone gives a clean 3-hourly series carrying all three measured variables and all three
quality codes, with zero duplicate timestamps measured across the sampled files. The parser
nonetheless deduplicates by timestamp and counts what it dropped, because the observations table
enforces `(station_id, observed_at)` uniqueness in the database (ADR-0005) — a duplicate that
survives to ingest fails much later and much less legibly.

### 5. Station identifiers were resolved against NOAA's catalogue, not derived by a rule

The same discipline as ADR-0013 §1. Each of the nine Meteostat stations was matched by great-circle
distance against every Indian entry in NOAA's `isd-history.csv`, and the winner confirmed on three
independent signals: distance, NOAA's station name, and elevation. The mapping that fell out is
uniform — ISD indexes a WMO station as `<wmo-id>0` with WBAN `99999` — and the unit tests now
assert that rule, so a later hand-edit breaks loudly.

Two stations show why matching on nearest distance alone would have been wrong. At Bangalore the
nearest catalogue entry is `433025` (HAL Airport, 0.03 km) but the correct one is `432960`
(3.83 km), which carries the WMO identifier Meteostat uses and the matching 888 m elevation. At
Thiruvananthapuram the nearest is `433720` at 0.01 km with an elevation of 4.6 m, while the right
station is `433710` at 3.30 km and 64 m — elevation is what distinguishes them.

### 6. No synthetic fallback here, unlike `make data`

`make data` must never block on the network (§1.1) and falls back to the generator. `make data-isd`
deliberately does not. A synthetic series carries no NOAA flags, so a fallback would manufacture a
validation set labelled by us and present it as external corroboration — it would answer the
judge's question with our own labels. A station that cannot be fetched is reported and left out;
the target exits 1 only if *nothing* was acquired.

### 7. What the acquired set actually contains — including where it is thin

`make data-isd` ran live against NCEI. Per-station figures are in `docs/ISD_PROFILE.md`
(GENERATED — §14.6 forbids hand-writing them anywhere else); the shape of the result is:

- Seven of nine stations have four full years, with sea-level pressure essentially complete.
- **AWS-005 (Bangalore) has no usable pressure** — very nearly every row is null. Its temperature
  and dew-point flags remain usable; its rows cannot exercise the pressure channel.
- **AWS-008 (Srinagar) has effectively no ISD coverage.** NCEI has no bulk file for 2021, 2022 or
  2023, and the 2024 file yields three SYNOP records with no pressure at all. Srinagar remains a
  full station in the Meteostat training set; it simply cannot contribute to real-label validation.
- **Every flag in this network is "suspect"; not one is "erroneous."** The erroneous count is zero
  at all nine stations. §14.4 must therefore be written as agreement against a *suspect* label, and
  the deck must not imply ISD hands us confirmed-bad observations.

The honest summary is that this yields a real-label validation set drawn from seven stations, and
that §14.4's hand-audit of disagreements matters more than any headline agreement rate — a
"suspect" flag is a conservative operational judgement, not ground truth. That framing is a
strength rather than a hedge: it is exactly the distinction §14.4 asks to be shown to a judge.

**Consequences.** `data/isd/` and `data/ISD_MANIFEST.json` join the P1 outputs, deliberately
separate from `data/raw/` so the yardstick never becomes part of what it measures. `make data-isd`
acquires, `make data-verify` now checksums both manifests, and `make data-profile` regenerates both
profiles. P4/§14.4 inherits a documented, measured set rather than an assumption about one.

---

## ADR-0015 — FaultLab: the sigma_r ordering problem, an unreachable §9.1 example, and base rate versus stratification

**Date:** 2026-09-03 (P2, ROADMAP §9)

**Context.** §9 specifies nine injectors, five realism rules and a six-part gate. Most of it is
mechanical. Six things are not, either because the roadmap under-determines them or because
following it literally would produce something wrong. Each is settled here.

### 1. `sigma_r` cannot exist yet, so injection takes it as an argument

§9.1 defines `sigma_r` as the MAD-based robust scale of a station's **temporal-model** residuals on
clean data. The temporal model is P3 (§17.2); FaultLab is P2. Inverting the phase order would mean
building LightGBM before the labels it is evaluated against exist.

**Decision:** `inject()` takes `sigma_r` as a parameter and never computes it. A model-free
estimator (`residual_scale.py`) supplies it for P2, using the **second difference** of the series:
a temporal model predicts level and local trend, and second differencing annihilates exactly the
locally-linear part, leaving what a model could not have predicted. For iid noise of scale `sigma`,
`Var(d2x) = 6*sigma**2`, hence the `sqrt(6)` divisor.

First differences were rejected, and the reason is quantified rather than asserted: on a noiseless
24-sample daily cycle of amplitude `A`, the second-difference estimator returns about 2.9 per cent
of `A` while a first-difference estimator returns about 19 per cent — 6.6 times more. Hourly
weather is dominated by the diurnal cycle, which a good model predicts, so `MAD(dx)` would report
predictable signal as unpredictability.

**The residual bias is an over-estimate, and that is the dangerous direction, not the safe one.**
Larger `sigma_r` means larger injected faults, which are easier to detect, which flatters every
metric — the same failure §9.2 attributes to an inflated base rate. A 10 degC diurnal swing
contributes roughly 0.29 degC of apparent noise, the same order as a real temperature sensor's true
noise, so `sigma_r` for temperature may be up to about twice its true value.

**Consequence, and it is a required P3 action rather than an optional one:** P3 must re-derive
`sigma_r` from real model residuals and **regenerate the suites**, not merely re-point a constant.
Until then, a fault labelled "mild" is a larger excursion than `k = 3` against true residuals would
give, and P2's severity bands are correspondingly easier than their names suggest.

### 2. §9.1's headline MULTIVARIATE example is unreachable in this schema

§9.1 offers two examples of a multivariate injection: "hold T, force RH so derived `Td > T`", or
"shift T so derived `e` jumps 3x".

The first cannot be done here. `Td` in this system is always *derived* from `(T, RH)` —
`ObservedValues` never carries an ingested dew point (§6.5), which `qc_layer0.evaluate_psychrometric`
states in its own docstring — so `Td > T` requires `RH > 100`. That is a plain §10.1 range
violation which Layer 0 catches with no multivariate reasoning at all. An injection catchable by a
range check cannot exercise the coherence channel it exists to test, which is the whole point of
the fault type §10.4 calls the differentiator.

**Decision:** implement the second example. Humidity moves alone so derived vapour pressure `e`
jumps by a factor (1.5 subtle, 3.0 obvious), while temperature and pressure hold. `e` is an
air-mass property that does not triple in an hour with the temperature unmoved, yet every
individual value stays comfortably in range and no single-variable check can see it. Direction is
chosen deterministically — upward preferred, downward when upward would push RH past 100 — so the
injection never manufactures the range violation it is designed to avoid.

Worth noting for §14.4 and the deck: this makes MULTIVARIATE a *vapour-pressure discontinuity*
rather than a psychrometric impossibility. Both are genuine multivariate faults; they are not the
same fault, and the narrative should say which one is being detected.

### 3. Base rate and severity stratification pull against each other

§9.2 requires both a 0.5-5 per cent base rate and mandatory severity stratification. One pass of
every declared (fault type, band, variable) triple is **92 injections**. On a four-year hourly
series that lands near 3.5-4.4 per cent — inside the range. On a three-month series it would be 17
per cent. The two rules are only jointly satisfiable on a long enough record.

**Decision:** a suite is exactly one full coverage pass, and the base rate is a **ceiling** that
pass must fit under, not a target to converge on. When one stratified pass cannot fit, the builder
raises rather than dropping a band — §9.2 says the realism rules "matter more than the injectors",
and of the two rules in tension, stratification is the one whose violation is undetectable in the
output. A too-short series is a fixable input; a suite silently missing its mild band is not.

The achieved rate is measured and reported per station, never assumed, and the gate re-checks it
against the manifest's own `faulted_rows / rows`.

### 4. A permanent fault is placed in the tail

`CALIBRATION_OFFSET` is permanent by definition (§9.1) — it faults every observation from its start
to the end of the record. Placed centrally in a four-year series it alone would fault half the
data, putting the suite far outside §9.2's range.

**Decision:** place it late enough that its tail fits the remaining budget. This is not a fudge but
the honest reading of "0.5-5 per cent **of observations**": a permanent offset beginning midway
through a record really does fault half of it, and such a record is not the regime §9.2 describes.

### 5. Where §9.1 gives three parameters for four bands

§9.1's ladders are uneven. SPIKE/DROP/DRIFT give four values (`k in {3, 6, 12, 25}`) and FROZEN
gives four durations, but NOISE gives three (`m in {2, 5, 10}`), MISSING three (`D in {1, 3, 12}`),
COMMUNICATION three (`D in {1, 6, 24}`), CALIBRATION_OFFSET three (`c in {1, 3, 8}`), and
MULTIVARIATE is graded "subtle / obvious" — two.

**Decision:** map the four bands onto the values §9.1 actually gives, duplicating a value rather
than inventing a fourth constant the roadmap does not supply. The tables are in `injectors.py`,
each annotated with the §9.1 row it comes from, and the unit tests assert them — so the mapping is
visible and falsifiable instead of buried in a branch.

### 6. Sealing detects modification; it cannot prevent reading

§9.3 requires `test/`'s SHA-256 to be committed and verified at P9. A hash cannot stop anyone
opening the files. What it does is make *changing* them detectable, so a threshold quietly re-tuned
after seeing the test set cannot be presented as one chosen in advance. `test/SEAL.json` is
committed; `make faultlab-verify` fails on any mismatch; and rebuilding an already-sealed suite
with a different digest is refused outright rather than silently re-sealed.

The suite Parquet itself is gitignored, like `data/raw/`. It is byte-reproducible from its seeds,
so committing hundreds of megabytes to prove what a hash already proves would be waste. The
manifests, the holdout record and the seal — the things that make a suite auditable — are committed.

### 7. §9.3 and §1.1 name the scenario directory differently

§9.3's code block puts the suites under `benchmarks/scenarios/`; §1.1's forbidden-actions list
spells the same directory `faultlab/scenarios/test/`. The §9.3 code block is the more specific of
the two and is what the build uses. Recorded so a future reader does not treat the §1.1 spelling as
a second, missing directory.

### 8. A defect this work found in its own first draft

The injectors originally reported the *requested window* as the affected rows rather than the rows
they actually touched. For SPIKE and DROP — single-sample faults by definition — a six-hour window
therefore labelled five clean observations as faulted. Every one of those would have scored as a
miss, quietly depressing recall for a detector that was entirely correct.

It was caught by a label test asserting that a label's window comes from the injection rather than
from the request, which is exactly the asymmetry §9.2 makes label completeness a gate for: the
error is invisible in the metric it corrupts. Each injector now reports its own scope — one sample
for SPIKE and DROP, the window for the interval faults, and everything from the start onward for
the permanent one — and both directions are regression-tested.

**Consequences.** `make faultlab` builds the three suites; `make faultlab-verify` is the P2 gate and
checks all six of §9.4's assertions against the built artefacts rather than against the builder.
27 station-suites were built over the nine vendored stations, one full stratified pass each.
Achieved base rates, faulted-row counts and holdout-window counts are recorded per station in the
committed `benchmarks/scenarios/*/MANIFEST.json` and `HOLDOUT.json`, and re-checked against §9.2's
range by the gate. They are not restated here: `DECISIONS.md` is exempt from the §14.6 provenance
check because its numbers are meant to be quoted external facts and configured choices, and a
measured result transcribed into an append-only document is exactly what that exemption is not for.
`test/` is sealed. P4's evaluation harness inherits ground truth whose known
weaknesses are written down here rather than discovered at benchmark time.

---

## ADR-0016 — The evaluation metrics: six conventions §14.2 leaves open, and a defect in the test that named them

**Date:** 2026-09-03 (P3, ROADMAP §14.2)

**Context.** §14.2 is a table of nine metric families with a one-line definition each. The
definitions are right, and they are not implementations. Six questions decide what each number
actually *means*, and §14.2 answers none of them — not by omission, but because they only appear
once you write the arithmetic down. Every one of them can move a cell of §14.3's table without
moving anything a reader would notice, so each is settled here rather than in a call site.

The stake is specific. §14.3 has fourteen rows scored on one sealed test set, and its whole purpose
is that the rows are comparable. A metric reimplemented per model is not a comparison; a metric
implemented once but under-specified is a comparison whose meaning nobody can state.

### 1. An undefined metric is `None`, never `0.0`

Precision with nothing flagged, recall with nothing to find, EEPR on a station with no extreme
event: each has an empty denominator. Returning `0.0` is the common shortcut and it is wrong in the
direction that matters — on a slide, `0.00` reads as "measured, and terrible", which is a much
stronger claim than "not measurable".

**Decision:** every rate is `float | None`, and `None` propagates. F1 is `None` when either half is
`None`. F1 is `0.0` only when both halves are defined and both are zero — a detector that flagged
and flagged nothing right has been measured, and its zero is real.

This is why the counts (`true_positives`, `false_positives`, `false_negatives`, `events`,
`detected`) are returned beside the rates rather than instead of them. A rate from four events and a
rate from four thousand read identically otherwise.

### 2. Two window conventions in one module, deliberately

Fault windows are inclusive of `t_end`; extreme-event windows are half-open. The asymmetry looks
like a bug and is not: the two come from different producers.

FaultLab labels record the rows an injection actually touched (ADR-0015 §8), so `t_end` is the last
faulted row. `HOLDOUT.json` windows are written on day boundaries — `2021-04-15T00:00:00+00:00` to
`2021-04-18T00:00:00+00:00` — so an inclusive end would pull in the first observation of the
following day and make consecutive windows overlap by one row.

**Decision:** `_closed_window` and `_half_open_window` are separate named helpers, each used by
exactly the metrics whose producer it matches, and both conventions are asserted by their own test.
One shared helper with a flag would be smaller, and would put the choice at the call site, which is
where it would eventually be got wrong.

### 3. A row with no score is excluded from the ranking, not ranked last

Average precision needs an ordering, and the feature library legitimately produces nulls: a rolling
statistic inside its warm-up window is null by design (`rolling.py`), so early rows have no score.

**Decision:** null-scored rows leave the ranking entirely, and the positives among the *scored* rows
are the denominator. A detector never shown a row should be neither rewarded nor penalised for it.
Ties break by original row order, so the number is reproducible.

**The defect this uncovered, and it was in the test rather than the code.** The test asserting this
policy placed its unscored row on a *clean* row, and hand-computing it showed two separate problems.
The asserted value was wrong — excluding a clean row from that fixture gives 1.0, not the
`(1 + 2/3) / 2` asserted. Worse, the fixture could not have distinguished the two policies at all: a
clean row ranked last sits below every positive and therefore never touches the precision at any
positive rank, so "excluded" and "ranked last" agree on it. The test named a behaviour it was
structurally incapable of observing.

Moving the null onto a *faulted* row fixes both. Excluding it gives `(1 + 2/3) / 2`; ranking it last
puts a third positive at rank 4 and gives `(1 + 2/3 + 3/4) / 3`. The two policies now disagree, which
is the only condition under which the assertion means anything. The test was written but never run
in the session that produced it, which is exactly the gap §1's "watch it fail" step exists to close.

### 4. The median detection delay is taken over detected events only

An undetected event has no delay. The alternatives are to score it as some large sentinel or to
exclude it.

**Decision:** exclude it, and report `detected` beside the median. A sentinel blends "slow" and
"missed" into a single number that means neither, and the misses are already fully reported by the
detection rate. The pairing is what keeps this honest: a detector that finds one event quickly
cannot look better than one that finds forty slightly slower, because the counts sit next to the
median.

Delay is counted in **samples**, not wall-clock time, as §14.2 defines it. A gap in the record would
otherwise be reported as delay the detector never had the opportunity to spend.

### 5. A window covering no observation is an error, not an empty result

A label or holdout window matching no row means the windows and the observations do not correspond.
Both directions of that mistake are silent, and they point opposite ways:

* an unmatched **fault** window can never be detected, so it depresses the detection rate of a
  detector that was never given the rows;
* an unmatched **extreme** window contains no flag, so it counts as preserved and *inflates* EEPR —
  the one metric §14.2 calls a signature nobody else reports, moved in the flattering direction, by
  a window that describes nothing.

**Decision:** both raise `ValueError` naming the window. This is the reasoning `labels.py` already
applies to label completeness: the error is invisible in the metric it corrupts, so it has to be
caught where it is still visible as an error.

Null flag values are rejected on the same grounds. A null flag is neither a detection nor a
rejection, and coercing it to `False` would silently credit a detector with a correct rejection on
every row it was unable to score.

### 6. The false-alarm denominator is clean station-days, and the sampling interval is a parameter

§14.2 defines FAR as "flags on the clean holdout ÷ station-days" and calls it the single most
operationally important number.

**Decision:** the denominator counts **clean** rows only. Charging false alarms against days that
were mostly faulted would let a noisy detector look quieter merely by being evaluated on a heavily
injected suite — the same class of error as an inflated base rate (§9.2).

The rows-per-day conversion is a keyword argument defaulting to the module constant, not a literal
`24` inside the function. Twenty-four rows is one station-day at the hourly sampling the vendored
network uses (§6.2) and four hours at the ten-minute sampling a real AWS may deliver, and a rate
that assumed the wrong one would be out by a factor of six in whichever direction flattered it.
Non-positive values raise rather than divide by zero.

**Consequences.** `backend/app/eval/metrics.py` is the single scorer for every row of §14.3, and it
holds no detector and no model — deliberately, so the baseline ladder and the full hybrid cannot
diverge in how they are measured. Its unit tests hand-compute every expected value from a fixture
small enough to check by eye, including both guard clauses, each of which was verified to fail the
suite when disabled.

The package sits at `backend/app/eval/`, outside `backend/app/engine/`, because it evaluates the
engine rather than being part of it. One consequence needs acting on: `[tool.mypy] files` covers
`backend/app/engine` only, so this package is not type-checked by `make ci` even though it passes
`mypy --strict` today. Extending that list changes the gate's surface, so it is carried as a
follow-up in `docs/STATE.md` rather than made silently here.

---

## ADR-0017 — `sigma_r` from seasonally-adjusted persistence, and the one deliberate re-seal

**Date:** 2026-09-03 (P3, ROADMAP §9.1, §14.6)

**Context.** ADR-0015 §1 left P3 a required action, not an optional one: re-derive `sigma_r` from
real model residuals and *regenerate* the suites, because the P2 second-difference estimator
over-states `sigma_r` on strongly diurnal variables and over-stating makes every injected fault
larger, easier, and every metric more flattering.

It also left a circular dependency. "Real model residuals" implies the temporal model, which is
P3's **last** task; the baseline ladder is its **next** one. Re-deriving after the ladder has run
means re-sealing after numbers have been measured against the old seal, which is exactly what §9.3
seals `test/` to prevent. So the re-derivation has to happen now, against a stand-in.

### 1. The estimator: a one-step naive forecast that removes the daily cycle

**Decision:** `sigma_r` is the robust scale of the residuals of

    x_hat(t) = x(t-1) + x(t-24) - x(t-25)

read aloud as "carry the last hour forward, plus whatever yesterday did over this same hour". It is
a genuine one-step-ahead forecast using only data strictly before `t`, so its residuals cannot
contain the future.

**Why it is the right shape.** For `x(t) = a + b*t + s(t)` with `s` of period `p`, the forecast is
*exact*: the trend terms collapse because `-1 - p + (p+1) = 0`, and the two `s(t-1)` cancel
outright. It annihilates a linear trend and any 24-periodic shape whatsoever — not merely a
sinusoid — which is precisely the class of structure a per-station temporal model with lag and
cyclic features will predict. What it leaves is much closer to what such a model could not have
predicted. For iid `e`, the residual `e(t) - e(t-1) - e(t-p) + e(t-p-1)` has variance `4*sigma**2`,
hence the divisor 2.

### 2. What was rejected, and it was measured rather than argued

The session directive proposed plain one-step persistence, `x_hat(t) = x(t-1)`. That is exactly the
first difference this project already rejected in ADR-0015 with a quantified argument, and measuring
it on the nine vendored stations confirmed the rejection rather than softening it. Median ratio of
each candidate's `sigma_r` to the second-difference estimator it would replace:

| candidate | temperature | pressure | humidity |
|---|---|---|---|
| plain persistence `x(t-1)` | 1.73x | 1.15x | 1.24x |
| seasonal-naive `x(t-24)` | 1.73x | 1.92x | 1.44x |
| harmonic regression + AR(1) | worse than second differences on all three | | |
| **seasonally-adjusted persistence** | **0.73x** | **0.54x** | **0.82x** |

Every alternative moves `sigma_r` **up**, which is the flattering direction; only the chosen one
moves it down. Adopting plain persistence would have regressed the very concern the re-derivation
exists to fix, while appearing to discharge it — the worst of both.

These ratios are an estimator comparison made once to choose a parameter, not a benchmark metric,
and they are reproducible from the committed data through `residual_scale` and
`seasonal_persistence_scale`. The **per-station `sigma_r` values themselves are deliberately not
restated here**: they are now recorded per station in each suite's generated `MANIFEST.json`, which
is what §14.6 means by a number originating in a generated file.

### 3. The re-seal, done once and made auditable

`test/` was re-sealed: digest `8d13666adc7c` (2026-09-02) superseded by `09c5ba9e6334`
(2026-09-03). No benchmark had been run against the old seal, so nothing measured was invalidated —
which is the only window in which this was ever going to be safe, and is why it was done before the
ladder rather than after it.

The builder previously refused any re-seal outright and exited 1. Deleting `SEAL.json` by hand
would have worked and would have left no trace, which is the failure mode worth engineering
against: a re-seal that happens silently is indistinguishable from one that happened because the
numbers came out badly. `build_faultlab.py` now takes an explicit `--reseal`, logs a warning when
given it, and writes `supersedes` and `superseded_at` into the new seal, so the replacement is
visible in the committed file rather than only in a commit message. Without the flag the refusal is
unchanged, and the refusal message now names what a deliberate re-seal would take.

A rebuild *without* `--reseal` afterwards reproduced digest `09c5ba9e6334` exactly, which
re-confirms PROP-05 determinism and confirms the manifest sits outside the seal.

### 4. Two defects the change surfaced, both in tests

**The shared scenario fixture was degenerate under the new estimator, and silently so.** It built
pressure from a pure 12-hour sinusoid and humidity from a pure 24-hour one. Both are 24-periodic,
so the new estimator annihilates them exactly and returned `sigma_r` of about `1.7e-13` and
`2.4e-13`. Every pressure and humidity fault built from that fixture changed the data by nothing at
all while still being fully labelled as faulted — a suite that would score perfect recall against a
detector that does nothing. Nothing failed, because the scenario tests assert labels, base rates and
coverage, never magnitudes. Fixed by giving every variable a seeded aperiodic component, which is
what real instruments produce.

**Nothing asserted that an injection changes the data.** That absence is what let the above hide, so
it is now a test: for each variable, a built suite's frame must differ from the clean frame by more
than a threshold no detector could see. Assert on the data, not only on the labels.

The `allow_degenerate=False` guard did not catch either, and the reason is worth recording: it tests
for an exact zero, and a float sinusoid leaves residuals at the `1e-16` level rather than at zero.
Detecting *near*-degeneracy would need a scale threshold relative to the instrument's resolution,
which the estimator does not know. The bound is stated rather than papered over — degeneracy is
detected exactly, and a real station record is never a perfect trend-plus-cycle to fifteen
significant figures.

**Consequences.** `[tool.mypy] files` now covers `backend/app/eval` as well as
`backend/app/engine`, so the evaluation harness is type-checked by `make ci` rather than only by
hand. `SuiteResult` carries `sigma_r` and each suite MANIFEST records it per station. The
second-difference `residual_scale` is retained as the documented predecessor and as the control in
the test that measures the improvement, not as dead code.

Gates at the time of writing: `make ci-python` — exit 0 (ruff, format, mypy over 15 files, 599
tests, provenance clean, contract-verify green); `make faultlab-verify` — exit 0 on all six §9.4
assertions against the regenerated, re-sealed artefacts. `make ci` remains unreachable while WSL is
absent, unchanged and still the deferred P0 blocker.

---

## ADR-0018 — The baseline ladder: where the threshold is chosen, and why the always-alarm point is refused

**Date:** 2026-09-03 (P3, ROADMAP §14.3)

**Context.** §14.3 makes the ladder mandatory and says why: prove the hybrid adds value before
claiming novelty. That argument only works if the baselines are implemented *well*. A strawman
ladder produces a results slide where the hybrid wins by a mile, which is the slide a judge who
knows the field will distrust — and the one that cannot survive "what did you compare against?".

Three decisions §14.3 does not make, each of which changes the table.

### 1. The operating point is chosen on `val` and applied to `test`

§9.3 seals `test/` so a threshold cannot be tuned against it. That rule is now executed by
`scripts/bench_baselines.py` rather than remembered: each rung is scored on `val`, its threshold is
the F1-maximising cut *there*, and that number is then applied unchanged to `test`. A rule enforced
by code survives a deadline; a rule written in a document does not.

### 2. The always-alarm detector is not an operating point

Found by running the ladder rather than by reasoning about it. The IQR-fence rung's F1-maximising
threshold came out at the bottom of its score range — a cut that flags *every* observation. At
§9.2's base rate of a few per cent, that is often genuinely F1-optimal: recall goes to one while
precision only falls to the base rate. The resulting detector alarms on every clean observation,
which is disqualifying under the metric §14.2 calls the single most operationally important number,
and it says nothing whatever about the IQR fence.

**Decision:** `select_threshold` excludes any cut equal to the minimum score, and returns infinity —
never fires — when nothing else is available. Stated positively: a detector that alarms on
everything has not been given an operating point, it has been given up on. Both the degenerate case
and the no-discrimination case are tested.

This is worth recording because it cuts the other way to the usual worry. The rule *lowers* the
baselines' recall, and a ladder tuned to flatter the hybrid would have left it in.

### 3. Pooling across nine stations is done by event and by row, never by averaging station rates

Nine stations cannot be scored by concatenating their frames: they share a time range, so a label
window from one station would match rows in another and report detections that never happened. Nor
can a pooled median detection delay be recovered from nine per-station medians — the median of
medians is a different statistic, and it weighs a station with one event as heavily as one with
forty.

**Decision:** `pool_event_metrics` collects every event's delay first and summarises once;
`pool_extreme_preservation` counts events for the strict EEPR and weights the graded companion by
*row*, so a station with eight window-rows and one with four are not treated as equal evidence.
Point-wise metrics, PR-AUC and the false-alarm rate pool by concatenation, which is exact for them.

**Consequences.** `make bench-baselines` is implemented and exits 0, writing
`benchmarks/results/<timestamp>-baselines.json` with the git SHA, seed, config hash, dataset
manifest hash, sealed suite digest, hardware string and every §14.2 metric, stratified by severity
band and fault type as §14.3 requires. **No number from that run is transcribed here or into any
other document**: §14.6 requires them to originate in the generated file, and `docs/BENCHMARKS.md`
is generated from it at P9.

Two properties of the run are worth flagging as structural rather than numeric, because they are
what the next phase is built on. Every rung's event detection rate is ordered gross above severe
above moderate above mild — five independent detectors agreeing on that ordering is strong evidence
that the suites and the metrics are consistent with each other. And the rungs separate cleanly into
"quiet but half-blind" and "sensitive but destroys the real extremes", with none doing both: that
gap is precisely what §11's extreme-event guard exists to close, and the ladder now measures it
rather than asserting it.

One consequence for the baselines' fairness is recorded rather than hidden: a partly-null
observation is scored on the channels that remain, so a MISSING fault is close to invisible to every
purely numeric rung — the numbers still present are all fine. That is a real limitation of the
baselines and a real advantage of a pipeline with Layer 0 in front of it, and it must be described
that way rather than presented as detection skill.

---

## ADR-0019 — P3's scope ends at the baseline ladder: "P3" on the temporal model is a priority tier, not a phase

**Date:** 2026-09-08

**Status:** Accepted. Closes the open question the ledger raised at the end of the ladder session.

**Context.** The previous session finished the baseline ladder, observed `make bench-baselines`
exit 0, and then declined to tag the phase, escalating a question to a human: *"§17.2 lists the
LightGBM temporal model inside P3 as well, and §2 makes it 'the primary temporal model'. Tag P3 at
the ladder, or hold the tag until the temporal model lands?"* That framing is wrong, and the tag was
held for a reason that does not exist.

**Decision.** **P3 is tagged at the baseline ladder.** Its scope is exactly what §17.2's P3 row
states — Polars feature library, leakage test, baseline ladder, evaluation harness — all four of
which are green. The LightGBM temporal model is **Channel C, and Channel C is P4**.

**The evidence, because this was asserted once already and got it backwards.**

1. **§17.2's P3 row does not mention a model.** Its work column reads: "Polars feature library,
   leakage test. Then the baseline ladder first (threshold, z-score, IQR, rolling MAD) and the
   evaluation harness. Build the harness before the fancy models — you cannot tell if a model helps
   without it." Its exit gate is "`make bench-baselines` produces a populated results JSON". The
   phrase "before the fancy models" places the models *outside* this phase, not inside it.
2. **LightGBM is named as Channel C.** §10.5: "*C — Temporal residual: per station, per variable, a
   LightGBM regressor predicting `x(t)` from lags + rolling + cyclic features … **This is also the
   primary corrector (§13).***" §17.2's **P4** row is "Channels A, B, C, D, E."
3. **The "P3" attached to the deep model is a priority tier.** §1's rejection table demotes the LSTM
   autoencoder "to **P3**, gated", and two rows above demotes spatial IDW/kriging "to **P3
   stretch**". Spatial IDW is *cut entirely* per §2 and `CLAUDE.md`. A phase cannot contain an item
   that has been cut, and "stretch" is not a phase word — so in that table P1/P2/P3 are
   must/should/could tiers. §7's stack table uses it the same way: "A GRU/LSTM is P3 and must beat
   this to ship", and "Deep model (**P3 only**) — PyTorch GRU autoencoder". A model that must beat
   LightGBM cannot sit in a phase that precedes LightGBM's own.

So two different meanings of the token "P3" collide in this document, and the ledger read the
priority-tier one as the phase one. **§2's "GRU/LSTM is P3" means priority-3/gated, not phase-3.**

**Consequence for `CLAUDE.md` and `docs/STATE.md`.** Neither is edited to redefine the token, because
ROADMAP.md is the contract and the ambiguity is genuinely in it. It is recorded here instead, so the
next session that meets "P3" on a model reads this ADR rather than re-deriving it. The one place it
must not be misread again is the phase checklist, and that now points at this ADR.

**Consequence for P4.** P4's scope is unchanged and now unambiguous: Channels A, B, C, D, E, with
Channel C carrying the LightGBM regressor and its `sigma_r` normalisation, and Channel D — the
thermodynamic coherence channel of §10.4 — getting the most care, since it is the differentiator.
The gated GRU/LSTM comparison is a priority-3 stretch item that ships only if it beats Channel C on
the sealed test set, and it is not a P3 or P4 obligation.

**A second observation, recorded because it is evidence and it was free.** `make bench-baselines`
was re-run at `21f01ae`, five days after the committed run at `d022791`. **The `results` block is
byte-identical** — every rung, every severity band, every fault type, every operating point. Only
`generated_at` and `git_sha` differ. The seed, config hash, dataset manifest hash and sealed suite
digest all match. §14.6 asks for the provenance fields that would *let* a run be reproduced; this is
the first time reproduction has actually been observed, and it covers the selection-on-val /
score-on-test path end to end. The second results file is committed alongside the first rather than
replacing it: it is independent evidence, and its `git_sha` names the commit whose code actually
produced it, which the earlier file — generated at `d022791` and committed in `21f01ae` — does not.

---

## ADR-0020 — The channel contract: bounded by construction, saturating rather than clipping

**Date:** 2026-09-08

**Status:** Accepted. First task of P4.

**Context.** Five channels feed one fusion. ADR-0006 fixed that fusion as **linear in five bounded
scores**, and that is not a stylistic choice — it is what makes the XAI decomposition exact and
free, which is why §11.3 can reject KernelSHAP as buying nothing. The linearity has a precondition
that is one line to state and easy to violate in five separate modules: every channel emits
`s_X ∈ [0,1]`. A channel returning `1.0000001` breaks §11.2's promise that the guard only ever
*reduces* a score, and breaks the decomposition's normalisation, and does both far from the channel
that caused it.

**Decision 1 — boundedness is structural, not conventional.** `ChannelOutput` validates on
construction and refuses an out-of-range score, a NaN score, or evidence whose length does not match
the score's. NaN is rejected by name because it satisfies neither `>= 0` nor `<= 1` — both
comparisons are false — so a naive range check passes it straight through into the fusion.

**Decision 2 — the two normalisers live in one place.** §10.4 scales `|Δe|` against a clean-data
percentile; §10.5 ranks Isolation Forest scores against the training-score distribution. Both are
"unbounded evidence becomes a bounded score", so both are written once — `saturate` and
`rank_against` — and proven once rather than re-derived per channel.

**Decision 3 — `saturate` is `x / (x + scale)`, not `min(x / scale, 1)`.** This is the real decision
in this ADR, and §10.4's wording ("normalised against … the 99.9th percentile as the scale") invites
the clipping form. Clipping was rejected on two grounds. It ties every sufficiently extreme fault at
exactly 1.0, and those ties land at the top of the ranking, which is precisely where precision is
measured — flattening the head of the PR curve costs real average precision. Worse, it makes a
40-sigma spike and a 4-sigma spike indistinguishable in the fused score, so §14.3's severity
stratification would be reported against a score structurally incapable of expressing severity. The
saturating form is strictly increasing everywhere, bounded by construction, and keeps the percentile
interpretable: it reads exactly 0.5 at the scale, so "0.5" means "at the edge of what this station
looked like while healthy".

Degenerate inputs follow the baseline ladder's existing rulings rather than inventing new ones, for
the reason the ladder already gave — a channel with no spread carries no evidence, and an infinity
would swamp every combination it entered. A non-positive scale scores every scored row `0.0`;
negative evidence clamps to `0.0`, since evidence is a magnitude and a negative one is a caller bug;
`+inf` maps to `1.0` **explicitly**, because IEEE `inf / (inf + scale)` is NaN and would escape the
range check; `None` and NaN stay `None`, because neither is zero evidence — both are silence.

**Decision 4 — `rank_against` uses `P(ref <= x)`.** Ties count as "at or below", so a value equal to
every reference point ranks 1.0 rather than 0.5. Fixed here so the channels using it cannot each
pick the other convention. An empty reference **raises** rather than scoring around the gap: a
channel scoring against nothing has not been fitted, and the feature library already takes exactly
this line for an absent input column.

**Decision 5 — channels are fitted, then applied.** Every normalisation reference is per-station and
must come from clean data — a reference contaminated by the faults it is meant to reveal is a
reference that hides them. So `fit` and `score` are separate protocol methods and an unfitted
channel is an error, not a silently unnormalised number.

**A defect found in a test, by watching it fail.** `test_saturate_never_reaches_one_for_finite_
evidence` asserted `x/(x+scale) < 1` at `x = 1e300` and failed. The code is right and the test was
wrong: the property holds in the reals but not in IEEE double, where `x + scale == x` once `scale`
drops below the ULP of `x` — above roughly `9e15 · scale` the sum is a no-op and the quotient is
exactly 1.0. That is the correct limit and stays inside `[0,1]`, so the test now asserts the
property at magnitudes evidence can actually reach and a second test pins the ceiling as deliberate
behaviour, so a later reader does not "fix" it into something that returns 1.0000000001. This is the
third time hand-checking a claim rather than accepting it has caught something (compare P1 defect 7
and ADR-0016 §3) — the difference this time is that the test was run before it was believed.

**A duplication removed, and the removal proved rather than asserted.** `baselines.py` carried a
private `_combine` — max across variables, nulls skipped, all-null restored to `None` — which is
exactly what the channels need and exactly the kind of second copy ADR-0011 recorded as a defect.
It now lives in the contract as `combine_max`, with the ladder importing it, and with two guards the
private version lacked: an empty input and unequal lengths both raise rather than silently
misaligning every row after the short column. **`make bench-baselines` was re-run after the change
and its `results` block is byte-identical to the committed pre-refactor run** — every rung, severity
band, fault type and selected operating point. The refactor is therefore verified as a no-op against
the numbers rather than argued to be one.

**Consequence.** The contract has no consumer yet, which is the one weakness of taking it first.
Channel A (statistical) lands next and is where it gets tested rather than admired; if the shape is
wrong, A is where that shows, and it is cheap to change with one implementation rather than five.

---

## ADR-0021 — Channel A: three views, a clean-fitted fence, and scales floored at published cutoffs

**Date:** 2026-09-08

**Status:** Accepted. Second task of P4, and the channel contract's first consumer.

**Context.** §10.5 specifies Channel A as "robust modified z-score `M_i = 0.6745(x_i − x̃)/MAD` on
rolling windows, IQR fence, plus station-climatological percentile position → `s_A`". That sentence
leaves four things open, and each is a decision the numbers will later depend on.

**Decision 1 — the rolling windows are 24 h and 168 h, not §10.3's full set.** The feature library
also emits 3- and 6-hour windows and they are actively wrong here: over three hours the diurnal
cycle *is* the signal, so a sunrise deviates strongly from its own 3-hour median while being
entirely normal. A window has to be long enough to contain the cycle it is meant to look past. A day
does; a week adds robustness against a fault that lasts a whole day. The windows combine by
maximum — a fault visible at one timescale and not another is still a fault.

**Decision 2 — the three views combine by maximum, as the three variables already do.** An
observation is as anomalous as the loudest thing that can be said about it. Averaging would let two
quiet views talk a third out of a finding, which is the same failure mode the ladder's convention 1
rejected for variables. The three views exist precisely because each is blind to something the
others catch: the z-score misses a value that is locally unremarkable and absurd for the season, the
fence misses anything inside the range, and the climatology catches a mild May night reading 4 °C
that neither of the others would question.

**Decision 3 — the fence is fitted on clean data, and this is one of two reasons Channel A should
beat the rung it overlaps.** The ladder's IQR rung takes its quartiles from the very frame it is
scoring, so a contaminated frame widens its own fence and hides the contamination. That was the
right choice *there* — a baseline should be the method as usually practised — and it is the wrong
choice here. The other reason is that everything is station-relative, which §10.3 demands in as many
words: "against that station's own climatology … not a global threshold". **Neither reason is a
tuned advantage**, which matters: if Channel A beats the rung, the answer to "how?" is structural
and survives a judge's follow-up question.

**Decision 4 — the normalising scale is `max(clean 99.9th percentile, a published floor)`.** The
percentile makes the scale station-relative. The floor exists because of a failure the fixtures
surfaced immediately: **if the clean data produces no evidence at all, every fitted percentile is
zero, every scale is degenerate, and the channel is silently blind.** A clean frame with no evidence
in it is not exotic — it is what a well-behaved station looks like under the robust statistics that
were chosen precisely to be unmoved by ordinary variation. Flooring also protects the other
direction: a very quiet station would otherwise fit a scale so small that ordinary variation
saturates the channel and every hour becomes an alarm.

The floors are published cutoffs, not chosen numbers, which is why they are allowed to exist at all
under §1.1's ban on invented thresholds:

* `ROBUST_FLOOR = 3.5` — Iglewicz and Hoaglin's modified z-score cutoff;
* `FENCE_FLOOR = 1.5` — Tukey's outer fence sits exactly 1.5 IQR beyond the inner fence, so one unit
  of excess is the step from "outlier" to "far out";
* `CLIMATOLOGY_FLOOR = 3.0` — the conventional three sigma.

Taking the *larger* of percentile and floor means a genuinely noisy station widens its own scale,
while no station narrows it below the point at which the statistic is conventionally interesting.

**Decision 5 — Channel A composes the feature library rather than recomputing it.** The rolling
median and MAD come from `features/rolling.py`, whose two-pass MAD is exact and whose docstring
already anticipated this channel; the climatology comes from `features/context.py`, whose reference
is built causally. A second implementation here would be two things that must agree forever, and the
copy would sit outside PROP-02's reach. A missing column therefore raises and names itself rather
than being skipped, because a channel silently scoring on two views instead of three says nothing
about being wrong.

**A defect in the code, found by a test that was written to catch a different thing.** A column that
is null all the way down — a sensor dead for the whole frame — carries polars' `Null` dtype, on
which `abs` is undefined, so the channel **raised** on exactly the input it most needs to survive.
Real feature frames arrive Float64 and would never have shown this; the all-null fixture did. Fixed
by casting before arithmetic rather than by special-casing the shape.

**A defect in a test, and the third of its kind.** `test_the_score_is_the_evidence_put_through_the_
shared_normaliser` claimed to score "a row whose only evidence is the fence excess" and its fixture
did not make that true: the default rolling median of 0.0 gave a temperature of 200 a robust z of
about 135, that view won the maximum, and the assertion compared the score against the wrong term.
The fixture now pins the median to the value being scored, and the test asserts the robust view is
silent *before* asserting what the score equals. Compare ADR-0016 §3 and ADR-0020 — three times now
a test has asserted something its own fixture could not demonstrate, and all three were caught by
computing what the fixture actually produces rather than assuming it. This one is the mildest: it
failed loudly rather than passing vacuously, because the two policies happened to disagree.

**Consequence.** The channel contract survived its first consumer without changing shape, which is
the question the previous task deliberately left open. `fit`/`score` split cleanly, `saturate` and
`combine_max` were used unmodified, and `ChannelOutput`'s range check never fired in anger — the
scores were in range because the normaliser guarantees it, which is the design working rather than
luck. **Channel A is not yet benchmarked.** §17.2's phase gate requires each channel to be scored
individually through `app/eval/metrics.py` against the same suites the ladder used; that runner is
the next task, and until it exists the claim that A beats its rungs is an argument, not a result.

---

## ADR-0022 — The channel benchmark runner: where the fit comes from, a gapped grid, and Channel A's first measured result

**Date:** 2026-09-08

**Status:** Accepted. Third task of P4, and the half of §17.2's P4 gate that is not `pytest`.

**Context.** §17.2's P4 exit gate is "`pytest tests/unit/channels -q` · **each channel benchmarked
individually**". `make bench-channels` is that second half. It is built now, with one channel
implemented rather than five, for the reason P3 already paid for in full: build the harness before
the models, because you cannot tell whether a channel helps without it. Every channel that follows
is measured as it lands rather than five unmeasured channels arriving together.

**Decision 1 — three suites, three jobs, and a fourth source for the fit.** The ladder needed only
two roles: choose the operating point on `val`, apply it to `test`. That rule is unchanged (§9.3,
ADR-0018 §1). Channels add a step the rungs never had — they must be *fitted* before they can score,
because a bounded score needs a normalising scale and §10.4/§10.5 say that scale comes from clean
data, per station.

The fit reads **`data/raw/`, the un-injected record FaultLab builds the suites from**, and not the
clean rows of a scenario suite. The distinction is not fussiness. Dropping faulted rows from an
injected suite leaves rows that are individually clean but whose **rolling windows still span the
injected neighbours**, so the fitted median, MAD and percentile are all quietly shifted by the very
faults they exist to reveal. The raw record has no injection anywhere, so its windows are clean too.

**The optimism this leaves, stated rather than buried.** `data/raw/` covers the same period as the
scenarios, so the fit sees the true clean distribution of the stretch being scored. In deployment a
channel would be fitted on history that itself contained undetected faults, so this reference is
cleaner than reality supplies. It is what §10.5 asks for, and it is recorded in every results file
as `fit_source` so a reader does not have to infer it.

**Decision 2 — the runner plumbing is shared, not copied.** `git_sha`, the provenance block, the
holdout loader, "an unscored row is not a flag", and the pooled metric calls now live in
`app/eval/harness.py`, used by both runners and by P5's ablation runner when it arrives. They must
agree on everything that is not the thing being measured, or §14.3's comparison between hybrid and
baselines stops meaning anything. It sits under `app/eval/` rather than in `scripts/` so mypy and
the coverage floors reach it. **The extraction was verified, not asserted**: `make bench-baselines`
re-run afterwards produced a `results` block byte-identical to the committed pre-extraction run,
with an identical key set.

**A defect the gate found on its first real run — one of the nine vendored stations is not on a
regular hourly grid.** It is short of a complete four-year record by a few dozen hours, and the
FaultLab suites inherit the gap. `build_features` **refused** it, correctly: every lag, rolling
window and pressure tendency is defined by position, so a silently missing hour would make `lag_1h`
mean two hours for every row after it and nothing anywhere would fail.

The reason this surfaced only now is worth recording, because it says something about test coverage
rather than about the station. **The baseline ladder never went through `build_features` at all** —
its rolling-MAD rung calls `add_rolling` directly and the other four read raw columns — so four
years of a gapped station passed through the entire P3 benchmark without complaint. The first code
to require the grid found the gap immediately, on its first run.

Fixed with `on_regular_hourly_grid`, which reindexes onto the complete grid and makes an unreported
hour an explicit row of nulls — the truthful encoding, and the one the rolling module's own
`MINIMUM_WINDOW_COVERAGE` rule was already written to handle. Rows are only ever added; a frame
already complete is returned untouched. Regularising is left to the **caller** rather than folded
into `build_features`, because the library's refusal to paper over a gap is a feature and should
stay one.

**One consequence, small but stated.** That station is now scored on slightly more rows by the
channel runner than the ladder scored it on. The added rows are entirely unobserved, so channels
return `None` for them, `average_precision` drops them and precision, recall and F1 are untouched;
only counts that include clean rows shift, by a few dozen out of several hundred thousand. Aligning
the ladder would change numbers already committed, so it is deliberately **not** done here and is
carried as a follow-up for the single P9 benchmark run.

**Decision 3 — Channel A's result is reported as measured, including the part that contradicts
ADR-0021.** Per §14.6 no number appears here; the run is in `benchmarks/results/`. The shape:

- **Every severity ordering holds.** Channel A's event detection rate is ordered gross above severe
  above moderate above mild, exactly as all five ladder rungs were. A sixth independent detector
  agreeing is further evidence that the suites, labels and metrics are consistent with each other.
- **ADR-0021 predicted Channel A would beat the ladder's z-score and IQR rungs, and that prediction
  is not borne out.** It detects substantially more events than either, but at a materially worse
  false-alarm rate, and its average precision is *not* better than the z-score rung's. The two
  structural advantages argued in ADR-0021 — a fence fitted on clean data, and station-relative
  scales — did not deliver a clear win on their own. **This is recorded as a negative result. It is
  not a reason to tune the channel, and certainly not against `test`.**
- **Channel A preserves almost none of the real extreme weather in the holdout.** It lands squarely
  in the "sensitive but destroys the real extremes" family the ladder's rolling-MAD rung occupies,
  rather than in the quiet-but-half-blind family.

That last point is the most useful thing this run produced, and it is not a disappointment — it is
§4 and §10.4's central claim arriving as a measurement instead of an assertion. **Genuine extreme
weather is genuinely statistically extreme**, so a purely statistical channel cannot separate it
from a sensor fault, however well fitted. Nothing in Channel A's three views looks at whether T, P
and RH remain thermodynamically coherent, which is the only evidence that distinguishes the two.
Channel D and §11.2's guard exist precisely to close that gap, and P4 now has the size of the gap
measured before the thing that closes it is written.

**Consequence.** `make bench-channels` is green and will re-run as each of B, C, D and E lands; each
addition changes `config_hash`, which is the point. The single-channel table is not a phase gate on
its own — §17.2's P4 gate needs all five channels — and the interesting comparison is not Channel A
against the rungs but Channel D against Channel A on the extreme-preservation row.

---

## ADR-0023 — The handoff contract fell out of step with the code, and every measured number was re-verified

**Date:** 2026-09-11

**Status:** Accepted. Opens the Day-12 session; no code changed, `docs/STATE.md` did.

**Context.** This session was asked to correct outstanding faults, redo the previous session's work,
and continue. The previous session (2026-09-08, Day 9) shipped three commits — the channel contract,
Channel A, and the benchmark runner — and left the working tree clean. The question worth answering
first was therefore not "what is broken" but "is any of it actually true", because a clean tree and
a green memory of a gate are not evidence.

**Finding 1 — the code is sound and every measured number reproduces.** Every gate was re-run from
scratch at `6914ae4`: `make ci-python`, `cov-physics`, `cov-engine`, `cov`, `faultlab-verify`,
`bench-baselines` and `bench-channels` all exit 0. More usefully, **both benchmarks were re-run and
compared field by field against their committed results**. Each produced a `results` block
byte-identical to the committed run — every operating point, severity band and fault type — with
`seed`, `config_hash`, `dataset_manifest_sha256` and `scenario_suite_digest` all matching, differing
only in `generated_at` and `git_sha`. The channel benchmark had never been reproduced before; it has
now. **Every measured number currently on this project's record has been reproduced at least once on
a later date than the run that produced it**, which is what §14.6's provenance block was designed to
make possible and had until now only been observed for the ladder.

**Finding 2 — the ledger, not the code, is where the faults were.** `docs/STATE.md` is named by
`CLAUDE.md` as the handoff contract, with the standing rule that if it does not fully describe where
the build is, it is wrong. It did not. Three faults, all introduced by the same mistake:

1. **The gate evidence described a mid-session state.** It recorded 672 tests over 17 source files.
   At `6914ae4` the true figures are **682 over 19** — `bench_channels.py` and `eval/harness.py`
   landed after the block was written and it was never revisited.
2. **`make bench-channels` was absent from the evidence entirely**, despite being the previous
   session's headline deliverable and half of §17.2's P4 exit gate.
3. **"Next action" instructed the reader to build the benchmark runner** — which was already built,
   committed, and ticked `[x]` in the checkbox list eight lines above it. A session following the
   handoff contract literally would have rebuilt finished work.

**Decision — the fix is a rule about ordering, not a bigger checklist.** The three faults share one
cause: the ledger was updated *before* the last commit of the session rather than after it. The
execution loop in `CLAUDE.md` step 5 already says commit *then* update `STATE.md`; what went wrong is
that the session updated the narrative early, committed code afterwards, and never returned. So the
rule this ADR adds is narrow: **the gate-evidence block is re-measured, not edited** — it is only
ever written by pasting the output of a run performed at the commit it claims to describe. A number
in it that nobody re-ran this session does not belong in it. That is the same discipline §14.6
already imposes on metrics, applied to gate counts, which had quietly escaped it.

**Finding 3 — today is the Day-12 reassessment, and it is due.** §17.2 sets a checkpoint on Day 12
with a fixed cut order. 2026-09-11 is Day 12. The engine is roughly a phase and a half behind: P4 is
three of eight items done and P5, scheduled to close today, has not started. The assessment is
recorded in `STATE.md`'s "Today" block. **The cut depth is logged as an open human decision rather
than taken here** — §17.2 pre-authorises the order, not the depth, and none of the four cuttable
items blocks P4 or P5, so the decision is not yet urgent. What is not in question: the extreme-event
guard, the ablation table and the FAR measurement are never cut, and two of the three are P5.

**Consequence.** No source file changed. `STATE.md`'s gate evidence, "Today", "Next action" and
"Open decisions" blocks did, and the number-provenance gate stays clean over 10 files. The next
action is now Channel D, which is where it should have pointed on Day 9.

---

## ADR-0024 — Channel D: the violation §10.4 names cannot be observed, and the differentiator is measured

**Date:** 2026-09-11

**Status:** Accepted. Fourth task of P4, and the channel §17.2 says gets the most care.

**Context.** Channel D is the differentiator. §4's central claim is that SkyGuard keeps genuine
extreme weather and rejects sensor failure that mimics it, and ADR-0022 turned the need for that
claim into a measurement: Channel A detects real extremes almost as readily as it detects faults,
because genuine extreme weather *is* statistically extreme. No refitting closes that gap. Only a
different question does — not "is this value unusual?" but "do T, P and RH still agree with each
other?" This is the channel that asks it.

**Decision 1 — the hard violation reads raw `humidity`, because `Td > T` is unobservable here.**
§10.4 words the impossible case as `Td > T` and asks for score 1.0. Written literally against this
codebase — comparing the `dew_point` column with `temperature` — that term **can never fire on any
input in the system**, and two independent mechanisms in `features/derive.py` guarantee it: below
saturation `td` is clamped to `t`, and above `RH = 100` the entire derived block is nulled. Both
behaviours are correct and were added for good reasons of their own; together they erase exactly the
evidence §10.4 wants read. A channel following the roadmap's wording would carry a term that is
silently dead rather than loudly wrong, which is the worse of the two failures.

So the channel tests `RH > 100` on the raw column. That is **not an approximation** of §10.4's
condition — it is the same condition. `e = e_s(T)·RH/100`, so `Td > T` iff `e > e_s(T)` iff
`RH > 100`. The comparison is strict: exactly 100 per cent is ordinary fog and monsoon cloud, and
`physics.dew_point` already documents that boundary for the same reason.
`test_the_derived_dew_point_column_can_never_show_the_violation` holds the design in place by
asserting the property that motivated it, rather than by a comment that would rot.

**And its measured contribution to the benchmark is exactly zero, which is stated rather than
hidden.** ADR-0015 already established that `Td > T` is unreachable through FaultLab: it requires
`RH > 100`, which is a plain Layer-0 range violation, and the multivariate injector deliberately
reverses direction rather than manufacture one. So every number Channel D scores comes from the
other two views. The term earns its place against *live* data, where a humidity sensor really can
report 105 per cent. Presenting it as contributing to the benchmarked result would be a claim the
suites do not support.

**Decision 2 — one view is floored and the other deliberately is not.** Channel A floors each of its
three scales at a published cutoff (3.5 modified sigmas, 1.5 IQRs, 3 sigma), so a very quiet station
cannot make it hypersensitive. Channel D's two normalised views are asymmetric here, and the
asymmetry is the point:

* **`|Δe|` gets no floor.** It is a physical magnitude in hPa, not a dimensionless statistic, and
  there is no published value at which a vapour-pressure change becomes "interesting". Any floor
  would be a number chosen rather than derived, which §1.1 forbids. The degenerate case — a station
  whose clean `Δe` never moves — is handled by `saturate`'s existing documented branch, which scores
  no evidence rather than infinite sensitivity.
* **The Mahalanobis distance is floored, because chi-squared supplies the cutoff `|Δe|` lacks.**
  Under multivariate normality the squared distance over `p` variables is chi-squared with `p`
  degrees of freedom, so its 99.9th percentile is exactly the conventional "not from that
  distribution" cutoff. It is **computed, not quoted**: at four degrees of freedom the survival
  function is elementary, `P(X > x) = exp(-x/2)·(1 + x/2)`, and the module inverts it by bisection.
  §1.1's rule about hardcoded expected values applies to constants too — a transcription error in a
  table lookup is invisible, and this one sets the sensitivity floor of the differentiating channel.
  Its test checks the identity rather than the digits.

`MinCovDet` rather than a classical covariance, for the same reason the fence is fitted on clean
data: a covariance estimated from data containing even a few faults is dragged toward them, and the
reference then hides what it exists to reveal.

**Decision 3 — a covariance that cannot be fitted makes the view silent *and* says so.** Three
degeneracies can stop the robust fit: too few complete clean rows (below twice the number of
variables plus one, where the estimator's own support set is no larger than the dimension and the
result is singular by construction), a cloud that is not full rank, and — defensively — a fit that
returns non-finite distances on its own training rows. In every case the Mahalanobis view is dropped
rather than used, and a warning is logged.

The subtlety worth recording: **`MinCovDet` warns rather than raises on a rank-deficient cloud**, and
that warning is the only signal its output is meaningless. The channel therefore turns warnings into
errors around the fit itself, in production code, instead of relying on the project's
`filterwarnings = error` pytest setting — that setting protects the tests, not the runtime path. A
differentiating channel that has quietly stopped differentiating is the most expensive silent
failure this project could ship, because nothing downstream can distinguish "coherent" from "not
looking".

**The measured result — §4's claim, arriving as a measurement.** Numbers live in
`benchmarks/results/` (§14.6), not here. Their shape:

* **Channel D preserves the great majority of the real extreme weather in the holdout, where Channel
  A preserved almost none.** This is the most important result the project has produced. §14.2's
  extreme-event preservation rate is the metric §4 exists to move, and between the statistical
  channel and the coherence channel it moves by more than an order of magnitude.
* **Its false-alarm rate is lower than Channel A's by two orders of magnitude**, and its pointwise
  precision and average precision are both far higher. The operating point was still chosen on `val`
  and applied to `test`, unchanged (ADR-0018 §1).
* **It detects the `MULTIVARIATE` fault type better than Channel A does** — the fault built to be
  invisible to every single-variable check, caught by the channel built to see it.
* **Every severity ordering holds**: gross above severe above moderate above mild.

**And where it is worse, which matters just as much.** Channel D's recall and overall event
detection rate are **below** Channel A's, and on two fault types it is close to blind: `FROZEN` and
`MISSING`. That is not a defect, and it is not tuning-away material — it is the architecture being
correct. **A frozen sensor emits deltas of exactly zero, which is perfectly coherent**, and a
missing one emits no deltas at all. A coherence detector cannot see a fault that preserves
coherence. This is the clearest evidence yet for why §11.1 fuses five channels instead of choosing
one: A and D fail on disjoint fault types, and Channel E — run-lengths, variance collapse, missing
runs — is precisely the channel that catches what D structurally cannot.

**Consequence.** `make bench-channels` exits 0 over two channels, and **Channel A's result block is
byte-identical to the single-channel run** — adding D perturbed nothing about how A is measured.
Only `config_hash` changed, which is what it is for. The P4 gate's `pytest` half passes over the
channels package. Channel E is next, and it is now next for a measured reason rather than an
ordering preference: it covers exactly the fault types this ADR shows Channel D cannot.

---

## ADR-0025 — The build runs on an Active Development Sequence, not on the calendar

**Date:** 2026-09-11

**Status:** Accepted by human directive. **Supersedes ROADMAP.md §17.2's scheduling column for all
planning purposes.** §17.2's *ordering* and its *cut list* survive; its dates and its Day-12 trigger
do not.

**Context.** §17.2 is a day-by-day table: P4 at Days 6–9, P5 at Days 9–11, a feature freeze at Day
18, and a reassessment trigger that fires "if you are behind on Day 12" with a fixed cut order
behind it. Two sessions in a row read that table against the wall clock and reported the build as
"behind" — ADR-0023's Day-12 assessment being the most recent — because calendar days had elapsed
between sessions in which no work happened.

That reading is wrong, and it is wrong in a way that costs something. Elapsed time in which nobody
worked is not slippage; it is absence. Treating it as slippage manufactures schedule pressure out of
nothing, and schedule pressure is precisely the condition under which the shortcuts §1.1 forbids
start to look reasonable — a narrowed test, a tuned constant, a phase declared green on a gate
nobody re-ran. A trigger that fires on the clock rather than on the work will eventually fire when
the build is perfectly healthy, and it will ask for cuts that no evidence supports.

**Decision — "Day X" denotes a position in the build order, and the sequence advances only when work
advances.** A gap in activity **pauses** the sequence; it does not fast-forward it. Three concrete
consequences:

1. **§17.2's Day-12 reassessment trigger is suspended.** No feature is cut, and no cut is proposed,
   on the basis of elapsed wall time.
2. **`docs/STATE.md` reports a sequence position, not a date.** Its "Today" section is now
   "Sequence position", and it states progress as items completed within the phase — currently P4 at
   4 of 8 — rather than as days ahead of or behind a table.
3. **No time-based cut question is logged under "Open decisions" again.** The entry ADR-0023 opened
   there is withdrawn rather than answered. If scope is ever reduced it will be a deliberate product
   choice argued on its merits, arriving as a directive.

**What explicitly survives.** §17.2 is not discarded, only its clock:

* the **phase ordering** — P4 → P5 → P6, with the channels that feed the extreme-event guard
  finishing before the guard is built;
* the **cut list**, retained as a contingency for a deliberate scope reduction rather than as
  something a date can trigger: correction ensemble → root-cause Stage 2 → health page → reanalysis
  channel;
* the **never-cut three** — the extreme-event guard, the ablation table, and the FAR measurement.
  §17.2 calls them what makes this project distinctive and nothing here weakens that.

**One fact recorded so the model cannot hide it.** The SIH26073 submission deadline is set by the
organisers and sits outside this project's control (`docs/PROBLEM_STATEMENT.md`). A sequence model
does not move it and does not claim to. It is simply not a planning input under this ADR: nothing is
cut against it, and no work is reordered because of it. It is noted here rather than omitted,
because a governance decision that quietly deletes an external constraint from the record is a worse
failure than one that states its own boundary.

**Why this is an ADR rather than an edit to `docs/ROADMAP.md`.** ROADMAP.md is the build contract and
`CLAUDE.md` gives it precedence on conflict, so a divergence from it is recorded here and superseded
by ADR rather than rewritten in place — the same treatment ADR-0019 gave §17.2's P3 row when that
was misread. The log stays append-only and the contract stays readable as what was originally
agreed.

**Consequence.** `docs/STATE.md`'s "Today" block became "Sequence position"; its "Open decisions"
section is empty again; `CLAUDE.md`'s binding-constraints section states the sequential model, so it
loads into every future session's context and the calendar misreading cannot recur from a cold
start. The next action is unchanged and was never date-driven: Channel E, which closes the `FROZEN`
and `MISSING` gaps ADR-0024 measured Channel D structurally cannot see.

---

## ADR-0026 — Channel E: the absence is the evidence, and a fault type nothing had ever detected

**Date:** 2026-09-11

**Status:** Accepted. Fifth task of P4. Channel E of five; B and C remain.

**Context.** Channel E was not built because the list said so. ADR-0024 *measured* Channel D as
structurally blind to two fault types and argued the blindness was correct rather than fixable: a
`FROZEN` sensor emits first differences of exactly zero, and zero is perfectly coherent; a `MISSING`
sensor emits no differences at all. A coherence detector cannot see a fault that preserves
coherence. §10.5's persistence channel — run-lengths, variance collapse, missing-run length, CUSUM —
is exactly the instrument for those, so it came next for a measured reason.

**Decision 1 — the "unscored" rule is deliberately inverted here, and only here.** Every other
channel returns `None` for an observation with nothing readable, because scoring a dead row `0.0`
credits the channel with a correct rejection it never made and corrupts average precision
(ADR-0016 §3). Channel E must do the opposite: **the absence is the evidence.** The feature library
leaves `identical_run` and `rollstd` null throughout a missing run, so the missing-run view is the
only view in the entire channel set that can speak on those rows. If it were silent for consistency,
`MISSING` would be invisible to every channel the project has. The rule is therefore inverted with a
reason rather than followed into uselessness.

**Decision 2 — repetitions, not run members.** The library's `identical_run` counts members and is
`1` for a fresh value. Normalising it directly would put a non-zero floor under every clean
observation in the record — the way a channel comes to look sensitive while saying nothing. The view
scores `identical_run - 1`: the number of times the value has actually repeated, zero until a value
recurs. The floor under its fitted scale is `1`, because one repetition is the first repeat there
can be. That is a definition, not a tuned constant.

**Decision 3 — variance collapse references the clean *low* tail, not the middle.** This is the only
view in the project that fires on a *small* number, so the obvious construction — compare against
the typical clean spread — is wrong in a specific and expensive way: half of all clean windows sit
below the median, so the channel would fire on half the record. The reference is the clean
distribution's `COLLAPSE_PERCENTILE`, written as `1 - SCALE_PERCENTILE` rather than as its own
number so the two tails are the same size by construction and neither can be moved without the
other. A calm night is quieter than average and scores nothing; only a window quieter than the
quietest clean tenth of a per cent scores at all.

The view exists separately from the run-length view because it catches what that one cannot: a
sensor stuck at a value but dithering in its last digit never repeats exactly, so `identical_run`
stays at one forever while the spread still collapses.

**Decision 4 — CUSUM keeps its published constants, and therefore its published scale.** Slack
`k = 0.5` and decision interval `h = 5` (Page, 1954; standard SPC practice) — `k` is half the shift
the chart is tuned to detect and the chart is tuned to one sigma. Two consequences follow and both
are deliberate:

* **Mean and standard deviation, not median and MAD.** CUSUM is defined on a sum of *standardised*
  deviations and its constants are stated in units of that standard deviation. Substituting a robust
  scale would leave `k = 0.5` meaning something other than what the literature says it means. The
  clean record is the right place to accept a non-robust estimator, being the one frame guaranteed
  to contain no faults.
* **A gap does not reset the statistic.** A missing observation neither updates nor restarts the
  sum; the carried value is emitted. A level shift is still in progress while the sensor is silent,
  and restarting at every gap would make a drift with gaps invisible — which is the combination a
  failing instrument actually produces.

`h` is used as the *floor* under the fitted scale rather than as a hard alarm threshold, because
this channel emits graded evidence and the operating point is chosen on `val` (ADR-0018 §1).

**Decision 5 — §10.5's ambiguity is held open structurally, not by intention.** §10.5 gives Channel
E a tension it must not resolve: persistence raises suspicion for drift and lowers it for genuine
extreme weather, and the extreme-event guard (§11.2) is what decides which. The guard is one of the
three things §17.2 never cuts, so a channel that quietly pre-empted it would remove the evidence the
project's distinguishing feature runs on. **The constraint is enforced by construction: no view in
this module reads any variable other than the one it is scoring.** Each variable's persistence comes
from its own columns alone, so there is no path by which cross-variable reasoning could enter.
`test_it_never_conditions_one_variables_evidence_on_another` asserts it on the evidence terms, with
a vacuity guard confirming the other variables really did differ between the two frames.

**The measured result.** Numbers live in `benchmarks/results/` (§14.6), not here.

* **Both gaps ADR-0024 identified are closed.** Channel E's detection rate on `FROZEN` and on
  `MISSING` is the best of the three channels built, on `MISSING` by a very large margin over a
  channel that scores exactly zero there.
* **`COMMUNICATION` was being detected by nothing at all.** Channels A and D both score exactly zero
  on it. Channel E detects three quarters of those events. This was not the goal of the task and is
  the more valuable finding: an entire fault type had no detector anywhere in the system, and the
  fact was invisible until a third channel was measured against the same suites.
* **Channel E has the highest extreme-event preservation rate of the three**, higher even than
  Channel D's. That is consistent rather than surprising: real extreme weather does not repeat a
  value exactly and does not stop reporting, so persistence evidence is close to orthogonal to
  genuine extremes. Its false-alarm rate is second only to Channel D's.
* **Every severity ordering holds** — gross above severe above moderate above mild.

**And the complementarity is now a table rather than a claim.** Across the nine fault types, the
best detector is Channel A on five, Channel D on one, and Channel E on three, and **no channel is
best on a fault type another channel is best on**. Channel E scores zero on `MULTIVARIATE`, `NOISE`
and `DROP`; Channel D scores zero on `MISSING`; Channel A scores zero on `COMMUNICATION`. §11.1's
decision to fuse five channels rather than select one is no longer an argument from design — it is
the only reading the measurements permit.

**Two defects, both in this session's own tests, both the same species.** Neither reached a commit,
and both are recorded because the species keeps recurring — this is its fourth and fifth appearance
(ADR-0016 §3, ADR-0020, ADR-0021):

1. **A fixture held the rolling spread constant**, which made the clean distribution's low tail and
   its middle the same number. The test asserting that collapse references the low tail *rather
   than* the middle was therefore structurally incapable of demonstrating the distinction, and it
   failed against correct code. The fixture now varies the spread.
2. **A test claimed to isolate the run-length view and did not.** It scored a value two sigma from
   the clean mean, which legitimately moves CUSUM, then asserted the total score was zero — testing
   the sum of four views while claiming to test one. It now scores at the clean mean and asserts the
   other views are silent *before* asserting what the score equals.

A third, milder instance was caught by inspection rather than by failure, and is the one worth
remembering: the non-resolution test originally compared *combined scores* between a coherent and an
incoherent frame, and it **passed** — but only because the fixture held pressure constant, giving it
a zero standard deviation that silenced its CUSUM view regardless of the frame. It was carried by a
degenerate reference rather than by the property it claimed. A passing test is not evidence that its
fixture could have failed.

In the first two cases the code was right and the test was wrong, and in both the failure was loud
rather than vacuous. The rule that keeps catching these is worth restating: a test must be checked
for whether its fixture *could* exhibit the property it asserts, not only for whether it passes.

**Consequence.** `make bench-channels` exits 0 over three channels and **Channels A and D are
byte-identical to the two-channel run** — adding E perturbed nothing about how either is measured;
only `config_hash` moved. `pytest backend/tests/unit/channels -q` is green. Channel B (Isolation
Forest) is next, then Channel C (the LightGBM temporal residual), and then P4's gate and tag.

---

## ADR-0027 — Channel B: a spec requirement that provably cannot matter, and a channel that has not earned its place

**Date:** 2026-09-11

**Status:** Accepted as *built and measured*. Channel B of five; **whether it ships is the P5
ablation's decision, not this ADR's.** Channel C remains.

**Context.** §10.5 gives Channel B three requirements: fit an Isolation Forest on the clean-training
feature matrix, set `contamination` from the measured clean-data outlier rate rather than leaving it
at `'auto'`, and convert `score_samples` to `[0, 1]` by rank against the training-score distribution.
All three are implemented. One of them turns out to be incapable of affecting the output, and that is
worth a section rather than a footnote.

**Finding 1 — `contamination` is provably inert here, and it is implemented anyway.** sklearn uses
`contamination` for exactly one purpose: placing `offset_`, the constant that turns `score_samples`
into `decision_function`. This channel ranks `score_samples`, which never consults `offset_`; and even
ranking `decision_function` would give identical output, because **a rank is invariant under any
monotone transformation** and a constant shift is one. So `s_B` cannot depend on `contamination`.

Requirements 2 and 3 of §10.5 therefore do not interact, and the roadmap could not have known that.
The response is to satisfy both rather than quietly drop one: the rate is measured, passed to the
estimator, and recorded on the reference, which is what makes `predict` and `decision_function`
meaningful to anything downstream that reaches for them. And
`test_contamination_cannot_change_the_score` **proves** the inertness — two forests, same seed,
contamination `0.001` and `0.4`, identical scores — rather than asserting it in prose. That test
exists because the opposite belief is the natural one, and someone trying to make Channel B more or
less sensitive would otherwise spend an afternoon turning that dial and conclude the channel was
broken.

**How the rate is measured, and why not with a forest.** Tukey's fence on the clean record: the
classical published definition of an outlier, independent of the estimator it configures. Measuring a
dataset's contamination *with the model whose contamination parameter you are setting* is circular,
and the circle closes quietly. It is measured over the three measured variables only, not over all
187 feature columns — a rate computed across lags and rolling statistics would count one excursion
once per column it propagated into, which is not an outlier rate but a smear. A measured rate of
exactly zero falls back to `'auto'`, because sklearn's interval is `(0, 0.5]` and zero is not in it;
the fallback is recorded rather than replaced by a small invented floor.

**Finding 2 — the silent-degradation hazard, and the guard against it.** `feature_columns` returns
whatever columns the frame happens to carry. Hand Channel B a raw observation frame and it fits a
forest on temperature, pressure and humidity alone — which **is** the baseline ladder's Isolation
Forest rung, the exact thing §14.3 measures Channel B against — and it would score plausibly forever
while secretly being the thing it was built to beat. Nothing downstream could tell. `fit` therefore
refuses any frame lacking the four derived physics columns, which exist only downstream of
`build_features`. This is the same species of defect as ADR-0024's dead `Td > T` term: a channel that
is silently not doing its job is worse than one that is loudly wrong.

**Finding 3 — `s_B` saturates and cannot reach 1.0 by extremity.** An Isolation Forest's anomaly
score is bounded above: a point isolable in a single split has the shortest path there is, and no
larger value scores higher. Some clean training rows already sit at that ceiling, so ranking against
them caps `s_B` short of 1.0 — a temperature of `1e12` scores exactly what `1e6` scores. This is a
real property of the estimator with a consequence for P5: **Channel B can never dominate the fusion
the way Channel D's hard supersaturation term deliberately does.** It is recorded because a test
originally asserted `s_B == 1.0` for an extreme row, which is a property Isolation Forests do not
have.

**Finding 4 — Channel B needs a long clean record, and says so when it does not have one.** The full
feature matrix includes the climatology z-scores, whose per-(hour, month) cells warm up over roughly
four months. On a real vendored station about nine rows in ten are complete across all 187 columns;
on a frame shorter than the warm-up, **none** are, and `fit` raises rather than fitting a forest on
nothing. Rows incomplete at score time come back `None` — a forest cannot place a point with a hole
in it, and scoring it clean would credit a rejection never made (ADR-0016 §3).

**Finding 5 — `rank_against` has its first consumer and it generalised.** The contract's second
normaliser was written and proven in ADR-0020 and had sat unused since. It needed no change. Both of
`base.py`'s normalisers have now been used by a channel other than the one they were written for,
which is the evidence the contract was worth pinning.

**The measured result, and it is not flattering.** Numbers live in `benchmarks/results/` (§14.6).
The expectation was written into `docs/STATE.md` **before** the run, so it cannot be rationalised
afterwards: Channel B is a general-purpose multivariate outlier detector over the whole feature
matrix, so it should overlap Channel A most and add least, and the honest question is not whether it
beats anything but whether it adds a fault type or severity band the other three miss.

**It does not.**

* Channel B has the **worst false-alarm rate of the four**, worse even than Channel A's, the
  **lowest pointwise precision**, and the **lowest average precision**.
* Its extreme-event preservation is close to Channel A's — it destroys real extreme weather, for the
  same reason A does and which §4 predicted: it is a statistical outlier detector, and genuine
  extremes are statistical outliers.
* It leads on exactly one fault type, `MULTIVARIATE` — and **Channel D already detects most of
  those**, so B's lead there is a small increment on ground already covered, bought at the highest
  false-alarm cost in the set.
* Every severity ordering holds: gross above severe above moderate above mild.

**What this ADR does *not* decide.** §14.3 says that if an ablation shows a channel contributes
nothing, cut it and say so. **This is not an ablation.** A single-channel table measures a channel
alone; the ablation measures what its *removal* costs the fusion, and those differ whenever a
channel's errors are decorrelated from the others'. A weak channel can still carry evidence no other
channel has, and the linear fusion is entitled to weight it near zero if it does not. So Channel B is
built, measured, and recorded as **not having earned its place on the single-channel table**, and the
`−B` row of §14.3's ablation at P5 is where the decision is properly made. Pre-empting it here would
be exactly the shortcut §14.3 exists to prevent, in the opposite direction from the usual one.

**Two test defects, both mine, both the recurring species.**

1. **The `s_B == 1.0` assertion above** — a property the estimator does not have. The test now pins
   the saturation instead, which is the more useful fact.
2. **An exactly-periodic fixture, for the third time in this project.** The real-library test built
   temperature as a value repeating identically every day, which gives every hour-of-day/month
   climatology cell zero variance, nulls `climatology_z` on *every* row, leaves no row complete across
   the matrix, and makes `fit` correctly refuse. ADR-0017 §4 recorded the first two occurrences of
   this trap and fixed those fixtures; nothing prevents the next one. **The pattern is now explicit:
   perfectly regular synthetic data annihilates any estimator that measures variation within a
   repeating cell**, and every fixture feeding a climatology, a residual scale or a covariance needs
   aperiodic noise.

In both cases the code was right and the test was wrong, and both failed loudly rather than
vacuously.

**Consequence.** `make bench-channels` exits 0 over four channels, and **Channels A, D and E are
byte-identical to the three-channel run** — only `config_hash` moved. The P4 gate's `pytest` half is
green. Channel C, the LightGBM temporal residual, is the last channel and also §13's primary
corrector, after which P4 can be gated and tagged.

---

## ADR-0028 — Channel C: three leaks §10.5's wording invites, a partial-history defect, and a forecaster looser than persistence

**Date:** 2026-09-11

**Status:** Accepted as *built and measured*. The fifth and last channel; P4's gate follows.

**Context.** §10.5: "per station, per variable, a LightGBM regressor predicting `x(t)` from lags +
rolling + cyclic features. `residual = |x − x̂|`, normalised by the station's robust residual scale
`σ_r` from clean validation data." It is also §13's primary corrector. Read literally against this
codebase, the sentence can be implemented in three ways that each leak, and none of them would fail
a test that was not written specifically to catch it.

**Decision 1 — no input may contain the hour being predicted.** PROP-02 guarantees every feature at
`t` is computable from data `≤ t`, and that bound *includes* `t`. The raw value, its first
difference, the derived physics, the climatology z and every rolling statistic at `t` all carry
`x(t)`; a forecaster handed "the feature matrix" predicts the target by reading it and every
residual collapses. So the model reads exactly what §10.5 names: the variable's lags, its rolling
statistics **shifted back one hour** (the shift `features/rolling.py` already tells a strictly-prior
consumer to apply), and the four cyclic columns. A test perturbs `x(t)` at one row, rebuilds the
features, and asserts that row's prediction is bit-identical while the next row's moves.

**Decision 2 — each variable is predicted from its own history only.** §13.1 builds its correction
ensemble from three *independent* estimators and assigns cross-variable reconstruction to the
third. Putting dew-point or vapour-pressure lags (both functions of RH) into the temperature model
would correlate estimators one and three and hollow out the inverse-MSE weighting, and would let a
humidity fault move temperature's residual — which §12's attribution reads per variable. A test
shifts humidity over two days and asserts temperature's and pressure's predictions do not move at
all.

**Decision 3 — cross-fitted in contiguous blocks with a purge, because the fit and the suites cover
the same years.** ADR-0022 fits every channel on `data/raw`, and FaultLab builds all three suites
over that same record. For a percentile that is mild optimism, recorded as `fit_source`. For a
regressor it is **memorisation**: a model trained on the clean value of every row it later scores
predicts that clean value back, and the residual on an injected row is simply the injection. The
fitted record is therefore split into `FOLDS = 4` contiguous blocks (a block is roughly one of the
four vendored years, so every held-out block's model has trained on about three full annual
cycles — a judgement tied to the record's shape, not a tuned number). Block `i` is predicted only
by a model trained on the other blocks with the `PURGE_HOURS` after block `i` also withheld: a lag
of `n` reads `t − n` and a shifted window of `w` covers `[t − w, t − 1]`, so the deepest reach is
the longest window and a training row closer than that after the block carries the block in its
inputs. Rows outside the fitted record — a live stream — go to one model fitted on all of it, which
saw none of them.

The test is exact rather than statistical: refit on a record whose temperature in one block is
shifted, and assert that block's predictions are **bit-identical** to the original fit's, for all
four blocks, with a vacuity guard that every other block's predictions did move. Identical training
rows plus a deterministic LightGBM give an identical model, so any leak — no cross-fitting, no purge,
a purge one hour short, in-span rows routed to the full model — breaks bit-identity.

*Rejected:* fitting on the whole record (memorisation, above); a forward-only chronological split
(every row before the first training block would be unscorable, and the val and test suites span
all four years, so a large share of both would go unscored); random K-fold (an hourly series is
autocorrelated, so a random split leaks through every neighbour — §14.1's reason for chronological
splits).

**Decision 4 — the scale.** `σ_r` is `MAD_TO_SIGMA · MAD` of the **out-of-fold** residuals on the
clean record, through `faultlab.residual_scale.robust_sigma` so the project has one robust-sigma
implementation. Under cross-fitting every row is some model's validation row, which is what §10.5's
"clean validation data" becomes. The score is `saturate(|r| / σ_r, scale)` with `scale` the clean
99.9th percentile of `|r| / σ_r` floored at Iglewicz and Hoaglin's cutoff — **Channel A's own
`SCALE_PERCENTILE` and `ROBUST_FLOOR`, imported rather than restated**, because the quantity is the
same kind of robust z and the two channels' scores should mean comparable things before fusion. A
variable that never varied on clean data has `σ_r = 0` and scores `0.0`, the stance `saturate`
takes on a zero scale (ADR-0020). LightGBM runs at its published defaults, made deterministic: there
is no labelled set to tune a residual model's capacity on that is not the benchmark.

**Decision 5 — the corrector interface.** `predict(frame)` returns `x̂` per variable, and the score's
evidence carries `{variable}_prediction`, `_residual` and `_residual_z`, so P6 never has to reach
inside the channel. A prediction exists wherever the variable's lag history is whole, *including*
rows whose own observation is missing — exactly the hour a corrector is asked about.

**The defect — partial history was scored, and it widened every station's scale.** The first version
scored any row with *at least one* lag observed. A test written to show the floor under the scale
could not do so on the generator's fixture (the floor never bound, so a mutation removing it
survived), and a bounded-noise fixture built to force it failed against the unmutated code. The
cause was not the floor: on that fixture the out-of-fold σ_r matched the hand derivation for uniform
noise, but the clean 99.9th percentile of `|r| / σ_r` was dominated entirely by the first handful of
hours of the record, where only three or four of the six lags exist and the model answers from
thin inputs. Excluding those rows brought the percentile under the floor. In production that defect
would have **widened every station's scale** (a less sensitive channel) and **raised alarms on the
clean hours after every gap**. The rule is now *all* lags observed; the rolling columns are not
required, because LightGBM routes their warm-up nulls natively and requiring them measured no
difference. The cost is stated: after a gap the channel is silent for a day, and the second hour of
a multi-hour gap has no temporal estimate, so §13's other two estimators carry it.

**Mutation check.** Eleven realistic breaks were applied one at a time and each failed its named
test: unshifted rolling statistics, a purge one hour short, no purge, no cross-fitting, another
variable's lags in the temperature model, `σ_r` from a standard deviation, `σ_r` from in-sample
residuals, no floor, division by a zero `σ_r`, partial history accepted, and no history accepted.

**One test defect, mine.** The normalisation test took `np.nanmax` across the three variables on
every row, including the first, where none is scored; numpy warns on an all-NaN slice and
`filterwarnings = error` failed it. The code was right. The test now takes the maximum only where
some variable is scored and asserts the rest are silent.

**The measured result.** Numbers live in `benchmarks/results/` (§14.6). The expectation was written
before the run's output was opened, and each point is scored against it rather than rewritten:

1. *Strong on abrupt faults* — **confirmed.** Channel C is the best of the five on `SPIKE` and `DROP`
   and detects nearly every `CALIBRATION_OFFSET`.
2. *Weak on slow `DRIFT`, because the lags follow it* — **wrong.** C is second only to Channel A on
   `DRIFT`. A plausible mechanism, not tested: the shifted week-long rolling statistics anchor the
   forecast to the pre-drift level, so the residual grows as the drift does.
3. *Zero on `MISSING`* — **wrong in the letter.** It is small but not zero. Rows inside a `MISSING`
   window whose *other* variables are still scored can be flagged at the channel's ordinary
   false-alarm rate, which is an inference consistent with Channel A's similar figure, not a
   measurement.
4. *`FROZEN` weak to moderate* — **roughly confirmed**; second to Channel E, well behind it.
5. *Poor extreme-event preservation* — **confirmed.** C preserves almost none of the real extremes,
   no better than Channel B and only slightly better than Channel A: a genuine extreme is by
   definition not predictable from the variable's own past. C belongs to the "sensitive" family, and
   §11.2's guard is still the thing that has to rescue it.
6. *An echo after each spike, costing precision* — **not measurable from this table.**
7. *Severity ordering holds* — **confirmed**, gross above severe above moderate above mild, the tenth
   detector in the project to agree.

**Not predicted: Channel C is the best of the five on `MULTIVARIATE`**, ahead of both Channel B,
which previously led it, and Channel D, which was built for it. A `MULTIVARIATE` fault moves each
variable by an amount unremarkable against its *range* but abrupt against its *own recent path*,
which is what a one-step forecaster measures; that is a hypothesis for why, not a test of it.

**Against the other channels.** C has the highest overall event detection rate of the five. Against
Channel A, its nearest relative, it is better on pointwise precision, F1, average precision and
false-alarm rate, and slightly better on extreme preservation. **Channel B now leads on no fault type
at all** — its one lead, `MULTIVARIATE`, has passed to C — which sharpens the question ADR-0027 left
for the `−B` ablation. The best detector per fault type is now A on `DRIFT` and `NOISE`; C on
`SPIKE`, `DROP` and `MULTIVARIATE`; E on `COMMUNICATION`, `FROZEN` and `MISSING`; and A and D tied at
the ceiling on `CALIBRATION_OFFSET`.

**Finding — Channel C's `σ_r` is looser than FaultLab's frozen `σ_r` at every station, on every
variable.** `docs/STATE.md` carried the instruction to report, never re-seal, if this differed. It
does, uniformly, in all twenty-seven station-variable pairs. Two consequences:

* **The benchmark does not flatter C by construction.** Faults are injected at `k · σ_r` with
  FaultLab's seasonal-persistence `σ_r`, a one-step forecast residual scale — the same *kind* of
  quantity C normalises by, which raised the worry that the suites were sized in C's own units.
  They are sized in *tighter* units than C's, so a fault is *smaller* in C's sigmas than its band
  name implies. The alignment runs against C, not for it.
* **This LightGBM is a weaker one-step forecaster than seasonally-adjusted persistence
  `x(t−1) + x(t−24) − x(t−25)` on the clean record.** Two hypotheses, neither tested: a tree ensemble
  predicting a *level* is piecewise-constant and extrapolates poorly across years whose levels
  differ, where predicting the *change* and adding it back would not; and the model has no `lag_25`,
  so it cannot form yesterday's hour-on-hour change that persistence uses. Two stations stand out
  with far larger ratios than the rest, which may reflect their own data resolution rather than the
  model. **None of this is acted on here.** Changing the model's target after the `test` numbers
  have been read is exactly the forking path §1.1 exists to close; the candidate is carried as a
  follow-up to be evaluated on `dev` and `val` only, and §13.4's correction benchmark at P6 will
  measure the corrector against named baselines regardless. The comparison was measured by an
  ad-hoc script this session and is **not yet in a generated file**, so it is stated here as a
  direction only; the follow-up must put it in `benchmarks/results/` before any figure is quoted.

**Consequence.** `make bench-channels` exits 0 over **five** channels, and Channels A, B, D and E are
byte-identical to the four-channel run — only `config_hash` moved. All five §10.4/§10.5 channels
exist, are unit-tested and are benchmarked individually, which is §17.2's P4 gate; the phase-end code
review (§22) precedes the tag. The §14.3 ladder's "Temporal residual alone" rung is now buildable.

---

## ADR-0029 — P4's phase-end review: a CUSUM that tracked the season, and three smaller corrections

**Date:** 2026-09-11

**Status:** Accepted. Resolves the four findings of P4's phase-end code review before the
`phase-4-green` tag. **Supersedes ADR-0026 Decision 4** (Channel E's CUSUM reference) and corrects a
claim in ADR-0024; the rest of both stands. The CUSUM redesign was decided by the human, twice: once
to fix before tagging, and again when the first proposed design failed its check.

**Context.** §22 requires a code review at every phase end. `engineering:code-review` is not installed;
the built-in `code-review` skill ran at high effort over `phase-3-green..HEAD` as the substitute and
reported four findings. None was accepted on the review's word: each was re-measured independently —
the first two on `data/raw`, the fourth on the `val` suite rather than by reopening sealed `test`
data — and all four held.

**Finding 1 (high) — Channel E's CUSUM tracked the season, not faults.** The chart standardised every
value against the mean and standard deviation of the *whole* clean record. Real temperature, pressure
and humidity sit on one side of a four-year mean for months, so the running sum climbed into the
hundreds on clean data, sat above `h` on nearly every row, and lifted Channel E's clean score onto a
seasonal floor. The step it exists to catch was invisible against that, and the value depended on
where the scored frame began. ADR-0026's fixtures were flat and season-free, so they could not show
it — the recurring fixture trap in a form the aperiodic-noise rule does not cover: **a fixture without
a season cannot reveal a seasonal defect.**

*The first proposed fix failed its own check, and is recorded as rejected.* Running CUSUM over the
library's `{variable}_climatology_z` — relative to the station's hour-of-day, month expectation —
removes the season, and the recommendation was to stop there. Checked on three stations' clean
records **before** any code was written, it did not work: weather anomalies persist for days, the
climatology z is strongly autocorrelated at lag one, and the chart still accumulated far above `h` on
most rows. That result went back to the human rather than being quietly replaced.

*Decision.* **CUSUM on AR(1)-whitened climatology residuals** — the standard residual control chart for
autocorrelated data. Per station and variable, `fit` estimates the clean z's mean, its lag-one
least-squares coefficient and the standard deviation of the innovations; the chart runs on
`u_t = ((z_t − mean) − φ·(z_{t−1} − mean)) / σ_e` with the published `k = 0.5` and `h = 5` unchanged,
which is the input those constants assume: mean zero, unit variance, no autocorrelation. Checked on
the same clean records, the whitened chart sits at or near zero and crosses `h` rarely. A row whose z
or whose predecessor's z is missing neither updates nor resets the chart; a clean z that never varied
makes it silent.

*The stated price.* A sustained step of `d` in z moves the whitened residual by only
`(1 − φ)·d / σ_e`, which on these persistent stations is below the slack for realistic offsets. The
chart therefore sees the **onset** of a large step far more readily than a small offset's persistence.

*Tests.* Seven replace ADR-0026's CUSUM tests, and the two that pin the defect are exact rather than
statistical: adding a **different constant to every month** of a generator record leaves the chart
unchanged to rounding (the old chart moved by hundreds), and on the generator's clean record the
chart's median sits well under one with rare excursions past `h`. The recursion is pinned by
hand-computed values on a fixture whose z has zero lag-one covariance, and a further test pins that
the whitening is *learned from* the climatology z — added because a mutation fitting it on the raw
value while scoring z first survived. Seven mutations, all killed. The CUSUM machinery moved to
`channels/cusum.py`, because `persistence.py` crossed the 400-line cap when the model arrived.

**Finding 2 (low) — the 3-hour variance-collapse window is silent on the vendored network.** Readings
are rounded, so three identical hours are ordinary and the clean low tail of the 3-hour spread is
exactly zero for all three variables; a zero reference silences the window by the rule `_collapse`
already documented. **The code was right; the module's claim that the window "catches a short freeze
while it is still happening" was not.** The docstring is corrected. The window is kept: the rule is
correct and would work on higher-resolution data, and short exact freezes are caught by the
identical-run view regardless.

**Finding 3 (low) — the channel runner recorded a seed its channels never received.** Every
`ChannelSpec` factory built its channel at defaults, so Channels B, C and D ran at `random_state=0`
while the results file and `config_hash` recorded `BENCHMARK_SEED`, which the ladder's Isolation
Forest rung does use. Fixed with `functools.partial`, and a test asserts the seed on the **fitted
estimators themselves** — the forest, the robust covariance, and every LightGBM model — so a seed
accepted and then not passed on also fails. Two measured consequences, both recorded:

* **Channel C's numbers did not move at all.** At LightGBM's defaults there is no bagging and no feature
  subsampling, so the seed is never consulted — the same species of inert parameter ADR-0027 proved
  for Channel B's `contamination`. It is still passed, because a later change enabling either would
  otherwise silently run under a different seed from the one recorded.
* **Channel B's moderate and severe bands now detect exactly the same number of events**, where before
  severe led by a handful. Severity ordering therefore holds for B only weakly — a tie, not an
  inversion — and B's separation of those two bands is within the variation its own seed produces.

**Finding 4 (low) — `RH > 100` does fire in the suites, contrary to ADR-0024.** ADR-0024 said Channel D's
hard violation "cannot fire anywhere in the FaultLab suites" and contributes exactly zero, reasoning
from ADR-0015's account of the *multivariate* injector. That reasoning covered one injector. The
humidity calibration-offset, drift, noise and spike injectors do not clamp at saturation, and the `val`
suite holds `RH > 100` rows inside labelled humidity faults at every station. The hard violation
therefore does contribute to D's benchmarked result, on faults a Layer-0 range check would also catch;
how much is not measured. `coherence.py`'s docstring is corrected, and ADR-0024's claim is superseded
by this paragraph. The sealed suites cannot be rebuilt, so the realism question — whether an injected
humidity fault should ever be a plain range violation — is carried to the P9 benchmark discussion.

**The re-measurement, against an expectation written before it ran.** Numbers in `benchmarks/results/`
(§14.6).

1. *Channel A byte-identical* — **confirmed.**
2. *B, C and D move only slightly, with no qualitative statement changed* — **confirmed.** C is
   byte-identical (above); D's change is invisible at the precision anyone would quote; B moved a
   little, and its extreme preservation now edges above C's. C still leads `MULTIVARIATE`, and B still
   leads no fault type.
3. *Channel E changes materially:*
   * *its operating point moves* — **confirmed**;
   * *it keeps its lead on `FROZEN`, `MISSING` and `COMMUNICATION`* — **confirmed, and strengthened**:
     it now detects every `MISSING` and `COMMUNICATION` event;
   * *`CALIBRATION_OFFSET` does not improve* — **wrong.** E's detection of calibration offsets nearly
     tripled. The expectation reasoned about *persistence* detection and forgot that an event
     counts as detected when any point inside it is flagged: the whitened chart's sensitivity to a
     step's onset is exactly what event-level detection rewards;
   * *extreme-event preservation stays high* — **wrong.** It fell substantially. Nothing added reads
     across variables, as predicted, but genuine extremes have abrupt onsets too, and the chart sees
     onsets. E remains the second-best preserver of real extremes after D but is no longer clearly in
     the "preserving" family.

   Overall E's recall and average precision roughly doubled and its F1 rose by about half, at a
   false-alarm rate several times higher — still far below A, B and C's.
4. *Severity ordering holds for every channel* — **holds strictly for A, C, D and E; weakly for B**
   (the tie above).

**Consequence for P5.** The old measurement of Channel E described a channel that no longer exists, and
the two wrong expectations are the more useful half of the result: E's CUSUM now trades extreme
preservation for step-onset detection, which is precisely the tension §10.5 says the guard (§11.2)
resolves, and precisely the question the `−E` ablation will price. Channel E still emits raw evidence
and does not resolve it. All five channels are green and benchmarked; P4 may be tagged.

---

## ADR-0030 — The fusion, and an ablation protocol fixed before the first number

**Date:** 2026-09-12

**Status:** Accepted. Opens P5. Records §11.1's two fusion variants, the treatment of a silent
channel, the renormalisation of the fixed weights under ablation, and the pre-registered protocol
by which §14.3's five ablation rows are judged. Does not supersede anything; ADR-0027's reading of
Channel B is the question this protocol answers rather than a decision it overturns.

**Context.** §11.1 asks for two fusion variants and says to report both "and let the numbers pick
the winner". §14.3 asks for five ablation rows and says that a channel contributing nothing is to be
cut and the cut said out loud. Those two sentences decide the shape of a whole phase, and the
decisions they leave open are exactly the ones that are unfalsifiable once a number has been seen.
So they are fixed here, first.

**Decision 1 — Two variants, both reported.** Fixed weights `F = Σ wᵢ·sᵢ / Σ wᵢ` over §11.1's
blueprint vector, and a logistic regression `sigmoid(β₀ + Σ βᵢ·sᵢ)` fitted on the pooled `val`
labels. The fixed weights are the transparent baseline and are not tuned — tuning is what the
learned variant is for, and a hand-tuned "fixed" vector would be a learned fusion that hides its
fitting.

**Decision 2 — A silent channel enters as zero, and only an all-silent row is unscored.** A channel
returns `None` where it could not score a row (ADR-0016 §3). Zero is "no evidence of a fault", which
is what silence means. The rejected alternative is renormalising per row over the channels that did
speak: that lets one surviving channel speak with the whole system's weight on exactly the rows
where the others had nothing to say, and makes `F` on neighbouring rows incomparable.

**Decision 3 — Under ablation the remaining fixed weights are renormalised.** Dropping a term
without renormalising caps the reduced system's score below one and moves every operating point for
a reason that has nothing to do with the channel removed. The comparison would then price the
missing weight rather than the missing evidence.

**Decision 4 — Each configuration is compared at its own best operating point.** Every system's
threshold is chosen on `val` to maximise F1 and applied unchanged to `test` (ADR-0018 §1). A shared
threshold would hand the full system an advantage it did not earn, since the threshold was chosen
for its score distribution.

**Decision 5 — Three pre-registered tests, one-sided, uncorrected.** Event detection and extreme-event
preservation are paired binary outcomes per event, so McNemar's exact test; precision is a ratio over
rows that are not independent, so a paired station-week block bootstrap. One-sided at `ALPHA` per
metric, with **no multiplicity correction** — the conservative direction for a removal decision,
because correcting would make each drop harder to call significant and so make a channel *easier* to
declare dead weight.

**Decision 6 — The verdict rule, and why "both variants".** A channel is **redundant** when its
removal causes no significant drop in event detection, precision or extreme preservation **in either
fusion variant**. A channel cut on one variant's evidence would have to be defended against the
other, and both are reported.

**Decision 7 — All five ablation rows are registered together.** `CONFIGURATIONS` names the full
system and `-A`, `-B`, `-C`, `-D`, `-E` before the first run. The staged alternative — run `-B`,
the live question from ADR-0027, then add the others — was rejected while it was still free to
reject: a set of questions assembled after reading the first answer is not a pre-registration, and
`-B` is precisely the row whose result would otherwise look chosen.

**What "not significant" will not mean.** A test that fails to reject is not evidence of equivalence.
With few discordant events it has little power, so the counts, the interval and the p-value are
reported beside every verdict.

**The run.** `make bench-ablation` exits 0 and writes
`benchmarks/results/20260911T210433Z-ablation.json`: both variants over all six configurations, the
three tests for each of the five removals, and a verdict per channel. Every number below lives in
that file; none is repeated here (§14.6).

**Result 1 — no channel is redundant, so nothing is cut.** Every one of the five removals causes a
significant drop on at least one metric in at least one variant. §14.3's instruction to cut a channel
that contributes nothing has no trigger, and that is itself the reportable finding: the five-channel
diagram is one nobody has to apologise for, because each channel was put at risk of removal by a rule
written before the evidence and each survived it.

**Result 2 — the learned fusion wins, and not narrowly.** §11.1 said to report both and let the
numbers pick the winner. The learned variant is better on every reported metric at once — precision,
F1, average precision, false-alarm rate, extreme-event preservation and event detection. **The learned
fusion is therefore the primary and the fixed weights become the transparent baseline row**, which is
the role §11.1 gave them. Nothing about the fixed variant is tuned in response to this; tuning it now
would be fitting a "fixed" vector to the test set.

**Result 3 — §11.1's blueprint weight vector is mispriced, and the ablation says where.** Channel E
carries the smallest blueprint weight and is the **largest** contributor to the learned fusion: its
removal is significant on all three metrics and roughly halves recall. Channel D dominates under the
fixed weights, as §4 predicted. So the blueprint vector's ordering is not the ordering the evidence
supports — which is an argument for the learned fusion rather than for hand-editing the vector.

**Result 4 — Channel B's doubt is resolved, and the answer differs by variant.** ADR-0027 found B
leading on no fault type alone. Under the **learned** fusion B earns its place: removing it costs
precision and extreme preservation, both significantly. Under the **fixed** weights removing it
*improves* precision, F1, average precision, false-alarm rate and extreme preservation, and only event
detection falls. B is not dead weight; it is **overweighted by the blueprint vector**, and the learned
fusion is where that is corrected. B ships.

**Result 5 — Channel A is the marginal channel, and Decision 6 is what keeps it.** Under the learned
fusion, removing A is significant on none of the three metrics and leaves F1 indistinguishable. It
survives only on the fixed variant's precision drop. Had the verdict rule read "in the primary
variant" rather than "in either variant", A would be cut today. Decision 6 was fixed before any number
existed, so the rule is applied as written and A stays — but **A is the channel to re-examine first**
if the question is ever reopened, and reopening it needs its own ADR and its own pre-registration.

**A limitation of the rule, recorded and deliberately not fixed.** The three tests are one-sided: they
can detect that removing a channel *hurts*, and they have no way to conclude that a channel *actively
harms* the system it is in. Result 4's fixed-weight row is exactly that case, and the rule cannot say
so. The rule is **not** rewritten after seeing the numbers — a verdict rule edited once its answers are
visible is not a pre-registration. The finding is instead handed to the two mechanisms that already
reprice channels on evidence: the learned fusion, and §11.2's guard. If a two-sided "harms" test is
ever wanted, it is pre-registered in a future ADR, before the run that would use it.

**What this sets up.** Extreme-event preservation for the full learned system is far from the level
§11.2 exists to reach, and the `-E` row prices the trade ADR-0029 introduced: E's whitened CUSUM is
simultaneously the fusion's largest contributor and a channel whose own extreme preservation fell.
**That tension is the extreme-event guard's job and it is the next P5 item.** The ablation is a
pre-guard measurement; §14.3's "+ Extreme-Event Guard" row is measured after the guard exists, against
this table.

---

## ADR-0031 — The extreme-event guard: coherence made decisive by multiplying, and a floor that makes the objective mean something

**Date:** 2026-09-12

**Status:** Accepted. Builds §11.2, one of §17.2's three never-cut items. Records how the gate's four
terms are defined and combined, why `lambda` is chosen against a floor rather than maximised, and
what is deliberately left out. Nothing is measured yet: this ADR is written **before** the guard's
first benchmark, for the reason ADR-0030 gives at length.

**Context.** ADR-0022 measured the problem the guard exists for: Channel A detects genuine extreme
events almost as readily as it detects faults, because a genuine extreme *is* statistically extreme.
No refitting closes that, because the question is wrong rather than the fit. §11.2 asks a different
question of the fused score — *is this excursion physically plausible?* — and answers it with a gate
`G` in `[0, 1]` that only ever reduces: `F* = F * (1 - lambda*G)`. ADR-0030's ablation made the need
concrete: extreme preservation for the full learned system sits far below what §11.2 exists to reach,
and the `-E` row prices exactly the trade ADR-0029 introduced.

**Decision 1 — The terms are built from the quantities §11.2 names, not by inverting Channel D.**
Channel D already asks whether T, P and RH agree; inverting its composite score would have been
cheaper and would have reused a fitted, benchmarked number. It is refused because the guard has to be
able to **say why it protected a row** (§11.3), and "Channel D was quiet" is not a reason a forecaster
can check. The guard reads `Td <= T`, the size and smoothness of `Delta e`, and the curvature of
`Td` — each a physical fact quotable in a narrative. It shares Channel D's *scales* (the clean 99.9th
percentile, `SCALE_PERCENTILE`) and its `saturate`, so "at the scale" means one thing engine-wide.

**Decision 2 — Coherence multiplies; the other three average.** §11.2 calls thermodynamic coherence
"the decisive term". `G = C * mean(persistence, rate, corroboration)` makes that structural rather
than aspirational: an incoherent excursion earns **no** protection however persistent, however
smooth, however textbook its co-movement. A weighted sum — the obvious alternative, and the shape
§11.1 uses for the fusion — would let three agreeable terms outvote physics, which is precisely how a
sensor fault dressed as weather gets itself protected. The other three are contributors: §11.2 says
only that "G rises with" them, so they average.

**Decision 3 — Silence never buys protection, and the rule differs by combination.** Aggregating
*within* one term across variables, a variable with nothing to say abstains and the others still
speak. Combining *distinct required* properties, any unknown makes the whole unknown. A null gate
protects nothing, so an unjudged row keeps its full anomaly score: **a guard that goes quiet fails
towards alarming, never towards silence.**

*This decision was forced by a test rather than by foresight, and the honest version is worth
recording.* The first implementation combined every term with Polars' `min_horizontal`, which
**ignores nulls**. A test written before the code — that an opening row with no curvature yet must be
unjudged — failed with `0.2 is None`: the duration half alone was carrying rows whose smoothness had
never been checked, granting protection on unexamined evidence, in the direction that hides faults.
It is the exact class of defect §1's execution loop puts the test first to catch, and it would not
have been visible in any aggregate number.

**Decision 4 — "`Delta e` small *or* smoothly varying" is implemented as a disjunction.** §11.2's
clause contains an "or" and it is load-bearing: a front can move `e` a long way every hour and remain
perfectly coherent provided it does so at a steady rate. `max` of the two halves, so either alone
carries the clause. Reading it as a conjunction would have made the guard refuse to protect frontal
passages — a large class of the real extremes it exists for.

**Decision 5 — `N` = 3 hourly observations, exposed rather than buried.** §11.2 fixes the shape
("lasts >= N intervals") and not the number, and names the counterexample: "a single sample returning
to baseline". `N` is therefore the smallest length that is unambiguously not that. Three is also
WMO's pressure-tendency interval, already in this codebase as `PRESSURE_TENDENCY_HOURS`, so duration
is measured on the same clock the pressure feature uses. A judgement, and the first thing to revise
if the guard turns out to protect too little.

**Decision 6 — `lambda` is chosen against a recall floor, not maximised.** Maximising EEPR alone has
a trivial optimum: `lambda = 1` with a generous gate silences the detector and preserves every
extreme there is. The floor is not a rail bolted on afterwards — it is the half of the objective that
makes the other half mean anything, which is why §11.2 says **both effects must be reported** and why
`LambdaChoice` carries the ungated baseline beside the chosen point. The floor is expressed as
**retention of ungated recall** rather than as an absolute recall: an absolute floor would mean
something different on every suite and would silently stop binding the moment the detector improved.
Both the retention and the grid are arguments, not constants.

**Decision 7 — A tie is won by the least intervention.** Equal preservation at two strengths selects
the weaker guard. The guard is a suppression mechanism; where suppression buys nothing measurable it
should not be applied.

**Decision 8 — Each `lambda` is re-thresholded, so each is judged at its own best operating point.**
Consistent with ADR-0030 decision 4 and ADR-0018 §1. Damping changes the score distribution, so a
shared threshold would price the distribution shift rather than the protection. `lambda` is chosen on
`val` and never on `test` (§9.3).

**Deliberately out of scope — §11.2's term 5, reanalysis agreement.** §11.2 gates it on "(if §10.6 is
enabled)", and §2 cut spatial IDW in favour of an *optional* ERA5 corroboration that ships only if it
measurably reduces FAR. It is not enabled, so the term is absent rather than stubbed. `SIGNATURES` is
a table precisely so that a fourth signature, or a fifth term, is an entry rather than a code path.

**What is not yet known.** No guard number exists. The "+ Extreme-Event Guard" row of §14.3's table is
measured against ADR-0030's pre-guard ablation, which is why that table was produced and reproduced
first. **A guard that preserves extremes by going blind to faults is worthless**, and the recall
column of that row is where that is proven either way — including, if the measurement says so, as a
negative result.

---

## ADR-0032 — Two corrections the guard's own benchmark forced, and the row it finally produced

**Date:** 2026-09-12

**Status:** Accepted. **Supersedes ADR-0031 decision 8** (re-thresholding per `lambda`) and corrects
the definition of ADR-0031's persistence term; every other decision in ADR-0031 stands. ADR-0030
decision 4 is **not** affected — re-thresholding remains correct for ablation rows, and the reason
the two differ is the substance of correction 2. The second correction was **decided by the human**,
not by the agent, for reasons recorded below.

**Context.** §11.2's guard was built, green and unmeasured at `81f01a1`. Its first benchmark returned
`lambda = 0` on both fusion variants: no protection applied, the guarded row identical to the ungated
one. Its second, after the first correction, returned `lambda = 0` again. Both investigations were
run on `val` only; the sealed `test` suite informed no design decision at any point.

**Correction 1 — the persistence term never checked that there was an excursion.** §11.2 reads "**the
excursion** lasts >= N intervals and its trajectory is smooth". The implementation carried "lasts"
and "smooth" and dropped the noun: it measured a same-sign run against the trailing median with **no
magnitude requirement at all**. The consequence is worse than a missing term, because *calm weather
is maximally plausible* — a motionless station is perfectly coherent, perfectly smooth and perfectly
slow. So the gate read near-constant, about 0.66, over every row of every station, and was
fractionally *lower* inside the real-extreme windows than outside them. A near-constant multiplicative
damping followed by a re-chosen threshold is arithmetically a no-op, which is precisely what
`lambda = 0` was reporting.

The fix adds magnitude — deviation from the station's own trailing median against its clean scale —
as a third required part of the term. **This is a defect against §11.2's text, identifiable without
reference to any measured number**, which is why it was corrected directly.

*It could not have been caught by the unit tests as written.* Every one passed, because their fixtures
exercised runs and curvature and never a calm station: the fixture shared the blind spot with the
code. It is the trap ADR-0029 named for Channel E's seasonal CUSUM, in a new costume — a fixture
cannot reveal a defect whose assumption it shares.

**Correction 2 — the operating point is held, not re-chosen per `lambda`.** ADR-0031 decision 8
re-selected the threshold on each candidate's damped scores, by analogy with ADR-0030 decision 4. The
analogy is false, and the false step is worth naming precisely:

* An **ablation row** is a *different detector*. Its score distribution is genuinely different, and
  comparing it at another detector's threshold would price the distribution rather than the channel.
  It earns its own operating point.
* The **guard** is not a different detector. It is the same detector with a correction applied *at*
  an operating point, and its entire purpose is to change which rows cross that point. Re-optimising
  F1 afterwards lowers the bar until everything the guard just unflagged is flagged again.

Measured on `val`, the learned variant's re-chosen threshold fell from 0.252 to 0.126 as `lambda`
rose, and EEPR *fell* with it. Held at the ungated operating point, EEPR rose monotonically instead.
The guard had been suppressing exactly the rows it was meant to, and the protocol had been handing
the detector a way to undo it.

**How this correction was made matters as much as what it says.** It was found by investigating a
disappointing number, and adopting it *improves the headline result*. That is the precise shape of
the thing ADR-0030 and ADR-0031 forbid — rewriting a rule once its answers are visible. The agent
therefore did **not** make it unilaterally: the evidence, the argument and three options (hold the
point and keep the floor; hold the point and also revisit the floor; change nothing and report
`lambda = 0` as a negative result) were put to the human, who chose to hold the operating point and
**leave the pre-registered recall floor untouched**. The floor's judgement value is unchanged from
ADR-0031 decision 6, and the larger EEPR gains it excludes are reported as refused candidates rather
than quietly unlocked.

**A hypothesis the data refuted, recorded because it was wrong.** Before the threshold sweep, the
stated explanation for the second `lambda = 0` was that the gate was too weak to push flagged extreme
rows below the operating point — a ceiling argument, since `F(1 - G)` with `G` near 0.5 can only
halve a score. It was checked rather than assumed, and it was **false**: 1242 of 1257 flagged extreme
rows on the fixed variant, and 185 of 217 on the learned, were rescuable even at `lambda = 1`. The
rows were always movable; the protocol was moving them back.

**A test that could not fail, and what replaced it.** The first two tests written for the held
operating point passed against the *unfixed* code, because the toy fixture could not distinguish the
two protocols. A search of the fixture space showed why: once damping clears the extremes entirely,
they stop influencing the F1 optimum and the re-chosen threshold returns to the ungated one, so the
divergence exists only in richer distributions like the real suites. The assertions were re-scoped to
the symptom the fixture does discriminate — under re-thresholding the candidate is refused
(`refused == (0.5,)`) because the bar moves up onto the faults; held, it is admissible
(`refused == ()`). A test that passes before the fix is decoration, and shipping one would have been
worse than shipping none.

**The row, measured.** `make bench-guard` exits 0 and writes
`benchmarks/results/20260911T222900Z-guard.json`. Numbers live there, not here (§14.6).

* **Learned fusion — the guard earns its place.** `lambda = 0.35` chosen on `val`. On `test` it buys a
  substantially lower false-alarm rate, higher precision and higher extreme-event preservation, for a
  small loss of recall and event detection, with F1 essentially unchanged and average precision
  slightly up. That is §11.2's trade, priced: **both effects are reported**, and the recall column is
  where the cost is visible rather than hidden.
* **Fixed weights — the guard cannot be applied at all.** All twenty positive candidates are refused:
  every one breaks the recall floor. The blueprint vector's fused score does not separate faults from
  real extremes well enough for suppression to be safe, which is consistent with ADR-0030's finding
  that the fixed variant is mispriced. Reported as `lambda = 0` and a full refusal list, not as a
  guard that "had no effect".

**What this does not settle.** The guard is tuned and measured once. It carries no byte-for-byte
reproduction yet, which every other measured number on the record has; that is owed before P5 is
tagged. And `lambda` is chosen at the point where the floor binds, so the floor — not the evidence —
is what caps the protection. Moving it is a live question, and one that needs its own
pre-registration and its own ADR, taken before the run that would benefit from it.
---

## ADR-0033 — §14.4's real-label evaluation: an external verdict, not an external dataset, and a metric chosen before the answer

**Date:** 2026-09-13 (P5, ROADMAP §14.4 item 2, carried follow-up 12)

**Context.** §6.1 says NOAA ISD "must not be skipped" and §14.4 calls it "the differentiating move"
— the prepared answer to "your faults are synthetic, so how do you know it works?". The data landed
in P1 and its limits were recorded (ADR-0014 §7). Nothing has been evaluated against it since. This
ADR fixes the protocol **before the first number exists**, for the same reason ADR-0030 and ADR-0031
did: this is the one evaluation on the record whose result is quotable to a judge, and a protocol
chosen after its answers are visible is not evidence.

### 1. The flags are joined onto `data/raw` by `(station, time)`; the detector runs on the hourly record

Measured first, not assumed: **every one of the ISD timestamps resolves in the Meteostat record — all
nine stations, no misses** — and at those timestamps the two sources carry the same temperature in
essentially every row, with pressure agreeing almost as closely. The runner re-measures this
agreement on each run and writes it into the results file, so the join is evidenced rather than
trusted.

The rejected alternative was to run the channels on the ISD record directly. It fails on mechanics:
ISD is a 3-hourly SYNOP product, `features_for` regularises to a **regular hourly grid** (ADR-0022),
and two-thirds of every lag, rolling window and tendency would be null. The channels would be scoring
a record they were never fitted for, and a null-driven silence would read as agreement.

**What this costs, stated plainly because the deck must not overclaim it.** ISD contributes an
independent **verdict**, not an independent **data stream**. These are the same observations our
record already holds, carrying a second opinion from an operational QC system. That is precisely what
§14.4 asks for — "real bad data with real labels", where the value is in the labels — but the claim
is "an external judgement on our data", never "an external dataset". §20.1's refusal list is extended
by that sentence.

### 2. A row is ISD-positive if **any** of its three quality codes is `SUSPECT` or `ERRONEOUS`

`ERRONEOUS` is named although ADR-0014 §7 established there is **not one such code in this network**.
Naming it keeps the rule from silently changing meaning if a later acquisition finds one, and keeps
the code honest about what it is looking for.

The row rule hides something the per-variable breakdown must show: **dew point carries the large
majority of this network's variable-flags**, temperature and pressure a small minority each. Dew point
is a *derived* variable in SkyGuard (§2 — T, P, RH measured, `Td` and `e` derived), so the majority of
NOAA's verdicts land on a quantity we compute rather than one we measure. That is not a reason to drop
them — §10.4's coherence channel reasons about exactly the T/Td/RH relation — but a headline that
averages over it would be hiding the most interesting part of the comparison. Both the pooled rate and
the per-variable split are reported.

### 3. Every station with at least one flagged row contributes; the rest are excluded and named

AWS-008 has effectively no ISD coverage (ADR-0014 §7) and carries no flags; it enters no rate. The
runner derives the contributing set from the data rather than hard-coding a station list, and writes
both the included and the excluded stations into the results file — a station silently dropping out
of a validation set is the kind of thing that is noticed three weeks later, in a deck.

### 4. The operating point is the one held from the guard run. Nothing is re-optimised on ISD

This is ADR-0032's lesson applied before it can be re-learned the expensive way. Choosing a threshold
against the ISD flags would fit the detector to the very yardstick meant to judge it, and the
resulting agreement would measure nothing but the fit. The shipping detector is evaluated exactly as
it ships, including the guard at its tuned `lambda`.

### 5. The primary quantity is **enrichment**, not precision, and certainly not F1

Registered before the run, with the reasoning, so it cannot be mistaken for a rescue after a
disappointing number:

* ISD flags a **very small fraction of a percent** of rows. The operating point was chosen to maximise
  F1 against FaultLab's injected fault rate, which is far higher by construction.
* Precision against ISD-suspect is therefore **near zero by arithmetic**, whatever the detector does,
  and F1 inherits that. Reporting either as the headline would be a misleading answer to the judge
  question this evaluation exists to answer.
* The quantity that carries information is whether SkyGuard's flags are **enriched** among the rows
  NOAA called suspect: the detection rate on ISD-suspect rows, against the detector's own overall flag
  rate **on the same record**. A detector flagging one row in twelve overall but one ISD-suspect row in
  three is agreeing with NOAA, and says so honestly without pretending to a precision it cannot have.
* Significance is a **one-sided Fisher exact test** on the 2x2 table, computed in exact integers by
  the same hypergeometric-tail method `mcnemar_drop` already uses for its binomial. No new dependency;
  scipy is not in this project and is not being added for one test.

**Both outcomes are registered as acceptable now.** Enrichment meaningfully above 1 with a small
p-value is real, reportable agreement between an unsupervised physics-led detector and an operational
QC system that has never seen it. Enrichment at or below 1 means the two are judging different things,
and **that is reported as the result** — §14.4's own text anticipates it by saying the audit of
disagreements matters more than the headline. Neither outcome may be renarrated after the fact.

### 6. All four shipping configurations are reported

Fixed and learned fusion, ungated and guarded, exactly as §14.3's guard row reports them. The guard is
refused outright on the fixed variant (ADR-0032), so that pair is expected to coincide; reporting it
anyway keeps the table honest rather than quietly dropping a column whose two halves match.

### 7. The run emits a disagreement sample for §14.4's hand-audit, and does not classify it itself

Both directions — NOAA-suspect and SkyGuard-silent, SkyGuard-flagged and NOAA-clean — sampled under
`BENCHMARK_SEED` and written beside the metrics. §14.4 wants these hand-classified, and §14.4 is right
that some will be cases where SkyGuard is correct and NOAA's flag is conservative. **An agent must not
adjudicate that**: it is the one item in §14 that deliberately requires human judgement, and an agent
grading its own detector's disagreements against its own yardstick is worth nothing. The runner
prepares the sample; a human classifies it; carried follow-up 13 is where that lands.

### 8. There is no time-based holdout, because this project has no chronological split to honour

§14.4 says "a held-out ISD subset". The phrase does not map onto this build: `dev`, `val` and `test`
differ by **injection seed**, not by period — all three span the same four years of the same record.
Manufacturing a date cut here would invent a split the rest of the evaluation does not use and make
this table incomparable with every other one.

The holdout that does exist is the one that matters, and it is total: **no ISD flag has informed any
fitted parameter, any threshold, any `lambda`, or any design decision anywhere in this build.** The
channels fit unsupervised on `data/raw`; thresholds and `lambda` were chosen on FaultLab's `val`. The
label set has been sealed by disuse since P1, which is a stronger guarantee than a date boundary and
is verifiable by grep rather than by trust.

### 9. The detector scores the record it was fitted on, and that biases the result downward

Stated before the run because it is the first thing a careful reader will ask. The channels are
fitted per station on `data/raw`, and this evaluation scores `data/raw` -- the same rows. There is no
label leakage (the fit is unsupervised and no ISD flag has been read by anything), but the rows NOAA
called suspect are inside each channel's own fitted reference distribution, and an unsupervised
detector fitted on a record is pulled toward calling that record normal.

The direction matters and it is the safe one: this can only **suppress** enrichment, never manufacture
it. A detector that has partly absorbed the suspect rows into its notion of normal will flag fewer of
them, so any enrichment measured here is a **lower bound** on what a cleanly-fitted detector would
show. Reported as a limitation rather than a confound, and it is not to be "corrected" by refitting on
a record with the flagged rows removed -- that would use the labels, and the whole value of this
evaluation is that they have never been used.

### 10. Features are computed on the full hourly grid; the comparison runs only on rows NOAA examined

These are two different row sets and conflating them would quietly wreck the table.

ISD is a 3-hourly SYNOP product and `data/raw` is hourly, so roughly two rows in three carry **no NOAA
verdict at all**. Such a row has not been called clean -- it has not been looked at. Counting it as a
negative would put rows NOAA never examined into the denominator of an agreement rate, which is
comparing SkyGuard against silence and would drag the base rate toward the detector's behaviour on
unexamined rows.

So: **scoring** uses features built on the complete hourly grid, because every lag, rolling window and
tendency is defined by a row's neighbours and scoring a sparse grid would change the meaning of every
feature (ADR-0022). **Evaluation** is then restricted to the rows that carry a quality code, so both
the detection rate and the base rate are conditional on the same row set -- which is what the 2x2
table requires and what makes the Fisher test valid. The results file reports both counts, the rows
scored and the rows judged, so the restriction is visible rather than implied.

**Consequences.** `backend/app/eval/real_labels.py` and `scripts/bench_isd.py` join the eval surface,
with `make bench-isd` as the gate. Carried follow-up 12 closes when it exits 0 and reproduces;
follow-up 13 gains its input but stays open until a human has classified the sample.
---

## ADR-0034 — Isotonic calibration: cross-fitted because the fusion already used `val`, and an invariant that keeps every existing table valid

**Date:** 2026-09-13 (P5, ROADMAP §11.1)

**Context.** §11.1 is one line — "isotonic regression on val. Only after calibration may you use the
word *probability* in the UI. Before that, it is an *anomaly score*" — plus four display bands. That
line is load-bearing well beyond P5: §15's payload carries `calibrated_probability` beside `score`,
and until the calibrator exists the UI is forbidden a word its own schema already uses. Written before
the first calibration number exists, as ADR-0030, ADR-0031 and ADR-0033 each were.

### 1. Both variants are calibrated, and both are reported

§11.1 says the learned fusion's "output is a probability you can calibrate", which invites calibrating
only that one. Both get it. The fixed-weight variant's output is a weighted mean of channel scores —
bounded in `[0, 1]` and therefore *shaped* like a probability while being nothing of the kind, which
is precisely the confusion §11.1's "before that, it is an anomaly score" exists to prevent. Leaving it
uncalibrated would leave the more misleading of the two numbers unlabelled.

### 2. Isotonic regression, clipped at the bounds

`sklearn.isotonic.IsotonicRegression`, monotone non-decreasing, `out_of_bounds="clip"`. sklearn is
already an engine dependency (`fusion.py`, `coherence.py`, `isolation.py`), so this adds none. Isotonic
rather than Platt scaling because §11.1 names it, and because a sigmoid assumes a parametric shape the
fused score has no reason to take.

### 3. Cross-fitted within `val`, because the learned fusion was already fitted there

This is the decision that matters, and it is the one §11.1's single line does not make.

The learned fusion's five coefficients are fitted on pooled `val` labels (ADR-0030). Fitting the
calibrator on `val` scores produced by that same fusion means the calibrator learns from **in-sample**
scores — scores that are already optimistically separated, because the model has seen those labels.
The calibrated probabilities would then be systematically over-confident on anything new, which is the
one failure mode a calibrator exists to remove.

So the shipping calibrator is fitted on **out-of-fold** scores: `val` is split into K contiguous time
blocks, the fusion is refitted on the other blocks for each fold, and each block is scored by a fusion
that never saw it. The calibrator is fitted on the pooled out-of-fold scores. This is what sklearn's
own `CalibratedClassifierCV` does, for this reason. The fixed-weight variant is fitted on nothing, so
it has no leak and is calibrated directly — but it goes through the identical code path, so the two
variants stay comparable.

**Contiguous time blocks, not random folds**, because the rows are a time series and neighbouring
hours share a fault window, a frozen run or a stretch of weather. Random folds would put a fault's own
neighbours in the training half and understate the optimism.

**The naive in-sample calibration is measured and reported beside the cross-fitted one.** With five
coefficients fitted on hundreds of thousands of rows the optimism may well be negligible — but
"probably negligible" is an assumption, and this project's rule is that such things are measured. If
the gap is small that is a finding worth having; if it is not, the cross-fitting has earned itself.

### 4. Measured on `test`, with a proper scoring rule and a reliability curve

Brier score (proper — it cannot be gamed by shading probabilities toward the base rate), expected
calibration error over fixed-width bins, and the full reliability curve as bin counts with mean
predicted against observed frequency. Reported **before and after** calibration for both variants, so
the improvement is visible rather than asserted. The raw fused score is treated as a probability for
the "before" row purely to make the comparison — which is exactly the misuse §11.1 forbids in the UI,
and it is labelled as such in the results file.

### 5. §11.1's four display bands are reported as occupancy *and* observed frequency

`0.00-0.30` Normal, `0.30-0.60` Watch, `0.60-0.80` Suspicious, `0.80-1.00` Critical. A band is a claim
made to an operator, so the run reports how many rows land in each band **and what fraction of them
were actually faulted**. A "Critical" band whose rows are faulted a third of the time is a broken
promise, and it would be invisible in any aggregate calibration number.

### 6. The invariant, corrected by the test that was written before the code

**The first draft of this decision was wrong, and is recorded as written rather than quietly fixed.**
It claimed that because isotonic regression is monotone non-decreasing it "cannot reorder rows", so
"every ranking metric — average precision, the PR curve, precision/recall/F1 — is unchanged by
construction". The test written against that claim failed immediately: average precision moved.

**Why.** Monotone non-decreasing means isotonic never **inverts** a pair. It says nothing about
**merging** them, and merging is most of what isotonic does — on the fixture that caught this, four
hundred distinct scores collapsed onto sixteen distinct probabilities. Average precision and the fine
structure of a PR curve depend on how rows *inside* a tie are resolved, so collapsing distinct scores
into ties moves them. Order preservation is strictly weaker than metric preservation, and the draft
conflated the two.

**The accurate invariant, which is the one that matters:**

1. Calibration **never inverts a pair**. Monotonicity does guarantee that much.
2. At any single operating point the flagged row set is preserved up to ties: every row flagged at a
   raw threshold is flagged at its transformed one.
3. **The committed tables stay valid because they are computed on the raw fused score, and calibration
   does not replace it.** §14.3's ablation table, the guard row and §14.4's real-label evaluation all
   score the raw score and continue to. The calibrated probability is an *additional* output travelling
   beside it — §15's payload carries `score` and `calibrated_probability` as separate fields for
   exactly this reason.

So nothing is re-measured and ADR-0030's frozen baseline stays frozen — but for the third reason, not
the first. A ranking metric computed *on the calibrated values* legitimately differs from the same
metric on the raw score, and anyone who reports one must not describe it as the other.

This is what writing the test first buys. The claim was plausible, it was written into a
pre-registration, and it was false; a test written afterwards would have been written to pass.

### 7. What the word "probability" unlocks, and what it does not

After this, `calibrated_probability` may be called a probability in the UI and in §15's payload. The
raw fused score may **not**, anywhere, at any time — it stays an *anomaly score*, and the two travel
together in the payload precisely so they cannot be confused. §11.1's three-way separation (anomaly
score, detection confidence, correction confidence) is unaffected: this ADR defines only the first
two's relationship, and correction confidence is P6's.

**Consequences.** `backend/app/engine/calibration.py` joins the engine surface and its 90% floor;
`scripts/bench_calibration.py` and `make bench-calibration` join the benchmark set. P5's calibration
checkbox closes when it exits 0 and reproduces.
---

## ADR-0035 — The ladder's sixth rung: a deliberately strong temporal baseline, not the shipping channel

**Date:** 2026-09-13 (P5, ROADMAP §14.3, carried follow-up 14)

**Context.** §14.3 lists six pure baselines before the hybrid rows. Five are measured and reproduced;
"Temporal residual alone" has never been built. It was due *with* the P5 ablation table and slipped,
which is recorded in `docs/STATE.md` rather than quietly carried. This ADR fixes what the rung is
before it is measured.

### 1. It is a self-contained baseline, not Channel C

The obvious reading — "Temporal residual alone means run Channel C by itself" — is wrong, and the
ladder itself says so. **Rung 5, "Isolation Forest alone", is not Channel B.** Channel B ships fitted
per station on the clean record with `base.py`'s machinery around it; rung 5 is a plain
`IsolationForest` fitted on the very frame it scores, in `baselines.py`, with a fixed seed. Every rung
in this ladder is self-contained by construction: one function, `(frame, seed) -> scores`, fitted on
nothing external.

That is what makes the ladder mean anything. Its job is "can a simple, standard method do this?" — the
question a judge asks — and the *component's* contribution is already priced by §14.3's ablation
table, where `-C` removes the fitted Channel C from the fusion. Putting the shipping channel in the
baseline half would answer the ablation's question twice and the ladder's question not at all.

So the rung is a temporal-residual detector written in `baselines.py`'s own idiom: per-variable score,
`combine_max` across the three measured variables, `None` where the row cannot be scored, `0.0` where
the scale is degenerate.

### 2. Seasonal (lag-24) persistence, not lag-1 — the baseline is made as strong as is honest

The residual is `r(t) = x(t) - x(t - 24h)`, scored as `|r(t)|` over the robust spread of `r` for that
variable. Lag-1 persistence was the other candidate and is rejected for two reasons.

**The weaker reason is technical.** These are hourly weather series with a strong diurnal cycle. A
lag-1 residual is dominated by time of day — it is systematically large near dawn and dusk and small
overnight — so a single global spread over-flags the fast-changing hours and under-flags the calm
ones. Differencing at 24 hours removes the diurnal term almost entirely.

**The stronger reason is that a ladder must not be rigged.** §14.3 exists to prove the hybrid beats
the baselines, and a baseline chosen for being easy to beat proves nothing. ADR-0028 already measured
that **seasonal persistence is tighter than Channel C's own LightGBM forecaster** on every station and
variable — so this rung is not a straw man but the strongest simple temporal detector available here,
and one already known to outperform part of the shipping system on its own terms. If the hybrid rows
beat it, that is worth something. If this rung beats a hybrid row on some metric, **that is reported,
not re-specified** — the same rule ADR-0030 applied when every channel was put at risk of removal.

The 24-hour warm-up is scored as silence (`None`), not as "found nothing", consistently with rung 4's
window warm-up. Silence is not a flag.

### 3. Adding a rung re-runs the whole ladder, and the other five must not move

The ladder's `config_hash` includes its rung list, so a sixth rung changes the hash and the whole
table is re-measured. The five existing rungs are deterministic functions of the same sealed suite, so
**their metrics must come back identical to the committed run.** That is registered here as a check
the run is compared against, not as an expectation. If any of the five moves, the new rung has
perturbed something it has no business touching, and the run is a failure rather than a new table.

**Consequences.** `temporal_residual` joins `backend/app/eval/baselines.py` and `BASELINE_LADDER`
gains a sixth entry. `make bench-baselines` continues to be the gate. Carried follow-up 14 closes when
it exits 0, the five prior rungs reproduce, and the table carries a byte-for-byte reproduction.
---

## ADR-0036 — §11.3's narrative: a paragraph that may only say what the evidence already proved

**Date:** 2026-09-13 (P5, ROADMAP §11.3 third layer)

**Context.** §11.3 has three layers. The first — the exact decomposition `w_i·s_i / Σ w_j·s_j` —
shipped with the fusion. The third is the plain-language paragraph §11.3 calls "what wins the judging
round", carrying the instruction that matters most: **"Generate it from the evidence, never hardcode
it."** This ADR fixes what the generator may and may not say, before it says anything.

The architecture anticipated this. `ChannelOutput.evidence` exists to carry "the intermediate terms
the XAI narrative names", and `ExtremeEventGuard.terms()` documents itself as "what §11.3's narrative
quotes". This is assembly, not invention — and the discipline is all in the refusals.

### 1. A pure, deterministic function of one evidence bundle

`narrate(evidence) -> Narrative`. No model, no language model, no network, no clock. The same bundle
must produce the same string byte-for-byte, because this paragraph is transcribed into a deck (§18)
and a sentence that drifts between runs is a sentence nobody can check.

### 2. It never asserts a root cause it was not handed

§11.3's worked example ends "Assessment: temperature sensor spike, not a weather event." That clause
comes from §12.1's root-cause rule tree, which is **P6 and does not exist**. The generator therefore
takes `root_cause` and `faulty_variable` as optional inputs, and when they are absent it **says they
are absent** rather than inferring a fault type from channel contributions.

This is the central refusal. Contributions say *which evidence fired*, never *what broke*: a high
coherence share is consistent with a temperature spike, a humidity sensor failure, or a genuine
micro-front. An XAI layer that guesses a diagnosis and states it in fluent English is strictly worse
than one that declines — it is wrong in exactly the register a reader is least able to challenge.

### 3. Every clause must cite a number that is present; a missing term drops its clause

No sentence is emitted whose supporting evidence is `None`. A dropped clause is recorded in the
`Narrative.omitted` list with the key that was missing, so the omission is visible to a caller rather
than being an invisible hole in a paragraph. Substituting a default and describing it in prose — "the
pressure reading is normal" when pressure was never scored — is the failure this prevents.

### 4. "Physically impossible" is reserved for an actual physical impossibility

§11.3's example contains the strongest sentence in the product: "which would require atmospheric water
vapour to have tripled in one minute — physically impossible." The generator emits language of that
strength **only** when the coherence channel's `supersaturation` evidence records a genuine violation
of the `Td <= T` constraint. Every weaker signal — a large `delta_e`, a high Mahalanobis distance,
absent corroboration — gets correspondingly weaker language: "inconsistent with", "not corroborated
by".

The strongest claim rests on the strictest evidence, or the paragraph is rhetoric.

### 5. The vocabulary rules already on the record are enforced here, not re-decided

The raw fused score is an **anomaly score** and never a probability (ADR-0034 decision 7); only a
calibrated value may be called one, and only when it is present. §20.1's refusal list applies in full:
no "WMO-compliant", no predicted failure date, no claim that the system is a scientific standard. The
narrative is the surface where these are most likely to be violated, because it is the only place the
system writes sentences.

### 6. Contributions arrive pre-computed, and the variant is the caller's business

`narrate` takes `contributions` as a mapping of channel to share. It does not choose between the fixed
and learned decomposition, because that choice belongs to whatever is scoring — and baking it in would
put a fusion-variant decision inside a text formatter, where nobody would look for it.

**Consequences.** `backend/app/engine/narrative.py` joins the engine surface and its 90% floor.
§11.3's second layer, TreeSHAP over Channel C's LightGBM, is **not** in this ADR and remains open; the
P5 checkbox covers both and does not close until it lands.
---

## ADR-0037 — §11.3's TreeSHAP layer: the model that predicted the row is the model that explains it

**Date:** 2026-09-14 (P5, ROADMAP §11.3 second layer)

**Context.** §11.3's second layer: "TreeSHAP on the LightGBM temporal model tells you *which features*
drove the residual (lag-1, hour-of-day, pressure tendency...). TreeSHAP on trees is exact and fast."
Layers one and three ship; this closes the set.

### 1. LightGBM's own `pred_contrib`, not the `shap` package

`booster.predict(X, pred_contrib=True)` returns exact TreeSHAP contributions plus a base value, from a
library already in `pyproject.toml`. The `shap` package would be a **new dependency** for something the
model computes itself, against §3's zero-runtime-budget and CPU-only constraints. §11.3 says TreeSHAP
on trees is exact; it does not say it must come from a particular package.

The exactness is **testable and is tested**: contributions summed with the base value must reproduce
the model's own prediction to floating-point tolerance. That identity is what separates "exact" from
"approximate", and asserting it is cheaper than trusting it.

### 2. The attribution must come from the model that actually made the prediction

This is the decision that matters, and getting it wrong would be invisible.

Channel C is **cross-fitted** (ADR-0028). `_route` sends a row inside block `i` of the fitted record to
`fold_models[i]` — the one model that never trained on it — and rows outside every block to
`full_model`. There are therefore several models in play, and they disagree, which is the entire point
of cross-fitting.

Explaining a row with `full_model` while `_route` predicted it with `fold_models[i]` would produce a
fluent, exact, *wrong* attribution: an exact explanation of a prediction that was never made. The
attribution reuses the identical routing, so the explanation is always of the number the system
actually produced.

### 3. It explains the **forecast**, not the anomaly score, and the wording must say so

The subtle one. TreeSHAP here attributes the model's *predicted value* — what the station was expected
to read. The anomaly evidence `s_C` is built from the **residual**, observed minus predicted. So a
large `lag_1` contribution means "yesterday's value is why we expected 31.8", **not** "lag_1 caused the
anomaly".

Conflating the two would put a confident causal claim in front of a judge that is precisely backwards.
The field is therefore named for what it holds, and §11.3's narrative clause introduces it as what
shaped the *expectation*. A feature attribution described as explaining the anomaly is worse than
none, for the same reason ADR-0036 refuses to name a fault type.

### 4. A row with no attribution gets none

Rows the channel could not score — no history, missing inputs — carry `None`, not a vector of zeros. A
zero contribution is a measurement ("this feature did not matter"); an absent one is silence. The
distinction is the same one `flag_at`, `contributions` and the calibrator all already make.

### 5. KernelSHAP on the Isolation Forest is refused, in code as well as in prose

§11.3 is explicit: "Explicitly **do not** put KernelSHAP on the Isolation Forest. It is slow,
approximate, and adds nothing you don't already get exactly." Channel B's contribution to the fused
score is already exact via §11.3's decomposition. Recorded here so that a later "explainability
improvement" has to argue against a decision rather than fill a perceived gap.

**Consequences.** `TemporalChannel.attribute()` joins Channel C, returning per-variable feature
contributions with their base value, and `NarrativeEvidence` gains an optional `feature_attribution`
whose clause names the top features that shaped the expectation. §11.3's three layers are then
complete and the split P5 checkbox closes.
---

## ADR-0038 — §14.1's station holdout: what "an unseen station" means when every channel is fitted per station

**Date:** 2026-09-14 (P5, ROADMAP §14.1, carried follow-up 11)

**Context.** §14.1 asks for a second split beside the chronological one — "train on stations 1-10, test
on stations 11-15, to measure generalisation to an unseen station. This directly answers *does it work
on a station you didn't train on?*" It has never been built, and `docs/STATE.md` has carried the claim
that it is **unmeasurable**, because every channel is fitted per station.

That claim is wrong, and this ADR is where it is corrected. It was imprecise about *which layer*
learns what.

### 1. Only the supervised layer can leak across stations, and that is what is held out

Two kinds of fitting happen here and they have different exposure:

* **The five channels are fitted per station on that station's own clean record, with no labels at
  all** (`fit_channels` reads `data/raw`). Nothing about station B reaches station A's channels, and
  no FaultLab label reaches any of them. A channel meeting a new station simply fits itself to that
  station's climatology, which is what a per-station unsupervised detector is *supposed* to do. This
  is **not leakage and is not held out** — holding it out would measure a system nobody proposes to
  ship.
* **The learned fusion's coefficients, the operating point, and the guard's `lambda` are fitted or
  tuned on pooled `val` labels across all nine stations** (ADR-0030, ADR-0032). These have genuinely
  seen every station. If they encode station-specific quirks rather than transferable structure, a
  station whose labels were never used will do worse — and *that* is the question §14.1 asks.

So the holdout is on the **supervised and tuned layer**: fusion coefficients, threshold and `lambda`
are re-derived from the training stations only, then applied unchanged to the held-out station.

The earlier "unmeasurable" note conflated the two kinds of fitting. It is corrected here rather than
quietly dropped, because it drove a follow-up for two phases.

### 2. Leave-one-station-out, not §14.1's literal 7/2 — a deviation, with its reason

§14.1's "1-10 / 11-15" assumes fifteen stations. The vendored network has **nine** (§6.2 permits
8-15), so the split needs restating in proportion regardless, and the obvious restatement — seven
fitted, two held out — has a defect: the answer then depends on *which two* were picked, and there are
thirty-six such pairs. Picking one and reporting it invites exactly the question the split exists to
foreclose.

**Leave-one-station-out across all nine** removes the choice. Every station is the unseen station
exactly once, every station's result is reported, and there is no pair to defend. It is also cheap
here for a structural reason: the channels are per-station and unsupervised, so they are fitted
**once** and reused across all nine folds; only the logistic regression, the threshold and `lambda`
are re-derived per fold, and those are seconds rather than minutes.

This is a deliberate departure from §14.1's literal text and is logged as one. The question §14.1 asks
is answered more completely, not less.

### 3. The comparison is against the same station under the all-station fit

A held-out number on its own says nothing — stations differ, and AWS-003 is not AWS-007. The reported
quantity is the **delta**: each station scored with a supervised layer that never saw it, against the
same station scored with the shipping all-station layer. That isolates the cost of being unseen from
the station simply being harder.

Both rows are reported per station and pooled, on the same sealed `test` suite and with the same
metrics as every other table here.

### 4. Registered in advance, all outcomes acceptable

**Some degradation is expected** and would be unremarkable: nine stations is a small pool from which
to learn five coefficients, and a held-out fold fits on eight.

**A large degradation would be a real finding** and must be reported as one: it would mean the fusion
encodes station-specific structure rather than the physics §4 claims it learns, and it would put a
caveat on every generalisation claim in the deck.

**No degradation at all is also a finding** — evidence that the five coefficients carry transferable
structure, which is the strongest version of §14.1's answer.

None of these may be renarrated afterwards, and the operating point is **not** re-tuned on the
held-out station under any of them: that would be fitting to the thing being measured, which
ADR-0032 already had to learn once.

### 5. It changes nothing that is already measured

The all-station tables — §14.3's ablation, the guard row, §14.4's real-label evaluation, §11.1's
calibration — are untouched. This runner adds a table; it does not revise one. The shipping
configuration remains the all-station fit, because shipping a model that deliberately ignores eight
ninths of its evidence would be worse on every station.

**Consequences.** `scripts/bench_holdout.py` and `make bench-holdout` join the benchmark set. Carried
follow-up 11 closes when it exits 0 and reproduces byte-for-byte.
---

## ADR-0039 — §12.1 stage 1: the rule tree is the incumbent, and its order is the specification

**Date:** 2026-09-14 (P6, ROADMAP §12.1)

**Context.** P6 opens with §12.1, which ships in two stages and is unusually explicit about their
relationship: stage 1 is an "**interpretable rule tree. No labels needed, fully auditable**"; stage 2
is "supervised LightGBM multiclass... **if time**", compared against stage 1 on the sealed test set —
and then the sentence that decides this ADR: "**if the tree wins, ship the tree — and say that you
measured it.**"

Two things already exist for it. The taxonomy was frozen at P0: `RootCause` in `app.schemas.common`,
kept deliberately separate from `FaultType` because §12.1 spells the multivariate case
`MULTIVARIATE_INCONSISTENCY` while §9.1 injects it as `MULTIVARIATE`. And
`docs/TESTING_MATRIX.md` already names the file and four of its cases — TM-05, TM-07, TM-09 and
TM-10 — as `unit/test_root_cause.py`, TODO, P6. This ADR does not invent the contract; it fixes the
decisions the contract leaves open.

### 1. The written order of the rules is the specification, and first match wins

§12.1 gives nine rules as an ordered list, and the order carries meaning that would vanish if they
were evaluated as independent predicates:

* `missing run >= 2 and ALL variables absent` precedes `missing run >= 1`, so a station-wide outage is
  **one** `COMMUNICATION` alert rather than three coincident `MISSING` ones. That is TM-09's
  expectation in the matrix, written as "one alert, not three".
* `MISSING` precedes `FROZEN`, because a gap is not a stuck sensor — and a variance test over a window
  of nulls would happily call it frozen.
* `SPIKE / DROP` precedes `DRIFT` and `CALIBRATION_OFFSET`, because a single isolated excursion
  satisfies "persistent same-sign residual" over a short enough window if nothing tested isolation
  first. TM-07 is the mirror of this and is the sharper case: a sustained step must come out
  `CALIBRATION_OFFSET` and **not** `SPIKE`, which is only true because the spike rule requires the
  series to *return* on the next sample.

So the tree is an ordered cascade with **first match wins**, in §12.1's written order, and a test
asserts the ordering rather than only the individual rules. Reordering then becomes a visible,
arguable change instead of a silent one.

### 2. No labels, at any point, in stage 1

"No labels needed" is the property that makes this deployable where it is actually wanted. §14.4's
clean-data audit runs on unmodified real observations where no label exists, and §11.3's narrative
wants a root cause for every alert it explains, not only for synthetic ones. Stage 1 therefore reads
the feature frame and the channel evidence and nothing else. A rule tuned against FaultLab labels
would be stage 2 wearing stage 1's clothes.

### 3. Every constant is a declared input, and none is tuned

The variance floor, the repeat count, the residual multiple and the rolling-std ratio are each
thresholds; each carries a `<!-- threshold: -->` marker naming where it comes from; none is chosen by
sweeping anything. Where §9.1's injection ladder already fixes a magnitude, the rule **reuses that
constant**, so the detector's notion of a spike and FaultLab's notion of a spike are the same number
rather than two numbers that happen to be close.

This is not fastidiousness. A rule tree whose constants were swept against the sealed test set is a
supervised model with extra steps, and it would beat stage 2 for the wrong reason.

### 4. `UNKNOWN` is an answer, and its rate is a reported number

§12.1's final branch is `otherwise -> UNKNOWN`. The tree is never to be pushed into guessing a class
to avoid it: a confident wrong root cause is worse than an admitted unknown, for the same reason
ADR-0036 refuses to let the narrative name a fault type it was not given. The `UNKNOWN` rate on both
the fault suite and the clean record is reported beside any confusion matrix, because a tree that
achieves accuracy by classifying almost nothing is a different object from one that classifies
confidently, and a single accuracy figure hides which you have.

### 5. Stage 2 must beat stage 1 on the sealed test set — registered before stage 2 exists

Registered now, while there is no classifier to be attached to anyone's hopes: **the rule tree is the
incumbent.** Stage 2 ships only if it measurably beats the tree on the sealed test set, with a
confusion matrix reported for both; if it does not, §12.1's instruction is to ship the tree **and say
that it was measured**. That is a negative result to be published, not a disappointment to be quietly
dropped.

Writing this before stage 2 exists is the whole point. The drift it guards against — "we built the
model, so we ship the model" — is easiest to resist before anyone has spent a day on the model.

### 6. It classifies a row; §12.2's attribution is a separate question

"What kind of fault" and "which sensor" are different outputs (§12.1 and §12.2), and §11.3's narrative
already takes them as two independent optional fields. Keeping them apart makes "confident fault type,
uncertain variable" expressible, which is the common real case. §12.2 gets its own ADR.

**Consequences.** `backend/app/engine/root_cause.py` joins the engine surface and its 90% floor,
emitting `RootCause` per row. `docs/TESTING_MATRIX.md` rows TM-05, TM-07 and TM-09 move to GREEN and
TM-10's P6 half is satisfied. §11.3's narrative gains a root cause to state in place of the refusal it
currently prints. The stage-1 versus stage-2 comparison carries its own runner and results file later
in P6.
---

## ADR-0040 — §12.2's attribution: §10.4's table decides, and two of its four rows name no sensor

**Date:** 2026-09-15 (P6, ROADMAP §12.2)

**Context.** §12.2 asks for *which sensor*, not just *what kind of fault*: "Use the `dT / dRH / de`
decision table in §10.4 plus per-variable residual magnitudes. Output:
`{"faulty_variable": "temperature", "attribution_confidence": 0.91}`." §10.4 calls that table "your
fault-attribution engine, your extreme-event guard, and your XAI narrative all at once" and says to
feature it on a slide. §12.1's rule tree shipped first; this is the other half of the pair §11.3's
narrative already accepts as two independent optional fields.

### 1. The table has four rows and only two of them name a sensor

The easy mistake is to read §10.4's table as a classifier over three variables. It is not. Two of its
four conclusions are **"Real event — preserve"**:

| `dT` | `dRH` | `de` | conclusion |
|---|---|---|---|
| large | ~0 | **large** | temperature is faulty |
| ~0 | large | **large** | humidity is faulty |
| large | large, opposite sign | **small** | real — warm-air advection |
| moderate | moderate | moderate but smooth and sustained | real — air-mass change |

So `faulty_variable` is **optional by construction**, and returning nothing is a first-class answer
rather than a failure to decide. An attribution layer that always names a sensor would convert every
genuine heat surge into a maintenance ticket — the precise failure §11.2's guard exists to prevent,
committed in the one field an operator is most likely to act on.

### 2. Pressure is not in the table, and the residual route is how it is reached

§10.4's table is about the `T`/`RH`/`e` relation; pressure appears nowhere in it. Pressure is
nonetheless a measured variable that fails. That is what §12.2's "**plus per-variable residual
magnitudes**" covers, and it is why the clause is there rather than being a second opinion on the same
question.

So attribution has two routes, in order: the **thermodynamic signature** when the table matches, and
the **largest standardised residual** otherwise. Pressure is only ever reached by the second. Stated
because a reader comparing the code against §10.4 would otherwise conclude the pressure path is
unimplemented rather than deliberately routed.

### 3. `attribution_confidence` is a margin, and it is **not** a probability

The confidence is the separation between the winning variable's evidence and the runner-up's,
normalised to `[0, 1]`. It answers "how much more does this look like the temperature sensor than the
next candidate", which is what an operator deciding where to send an engineer actually needs.

It is **not calibrated and must never be called a probability**, in the UI or the deck. ADR-0034 spent
an entire P5 item earning that word for `calibrated_probability` by fitting isotonic regression on
`val`; nothing of the sort has been done here, and §15's payload keeps `attribution_confidence` as its
own field precisely so the two cannot be confused. A calibrated attribution confidence would need its
own labelled fit and its own ADR.

### 3a. The margin scale is §9.1's gross rung, because the first choice made the field useless

Recorded because it was caught by a test rather than by reasoning. The confidence saturates at 1 once
the winning margin reaches a set size, and that size was first set at 6 standardised units — barely
above §9.1's **mild** rung of 3. Every fault above trivial therefore reported `1.00`, including a
modest temperature spike, which is a field that looks certain while carrying no information. §15's own
example payload shows `0.91`, not `1.00`, which should have been the clue.

It is now §9.1's **gross** multiple, so the field spans the severity range the system is actually
built for: a mild spike earns a modest confidence and only a textbook case — §10.4's own worked
example, `T` 31 to 55 at unchanged `RH` — reaches 1.

### 4. No labels, same as stage 1

§12.1's tree reads the frame and nothing else, so it can run on real observations where no label
exists. Attribution inherits that constraint for the same reason: §11.3's narrative wants a faulty
variable on real alerts, and §14.4's audit has no labels at all. The cut points for "large" and
"small" are declared inputs scaled from the clean record, never swept against a suite.

### 5. It does not re-decide what the guard decides

Rows 3 and 4 overlap with §11.2's extreme-event guard, which already prices whether an excursion is
real. Attribution does not re-litigate that: it reports **no faulty variable** when the signature is
the advection one, and leaves the keep-or-flag decision to the guard and the fusion. Two components
quietly voting on the same question with different thresholds is how a system starts disagreeing with
itself in front of a judge.

**Consequences.** `backend/app/engine/attribution.py` joins the engine surface and its 90% floor,
emitting `{faulty_variable, confidence, signature}` per row. §11.3's narrative needs no change — it
already takes `faulty_variable` as an optional field and states it when supplied. The P6 checkbox for
§12.2 closes with it.
---

## ADR-0041 — §12.3's health index: per variable, Theil–Sen with a real interval, and no failure date by construction

**Date:** 2026-09-15 (P6, ROADMAP §12.3)

**Context.** §12.3 gives the formula, the estimator and one prohibition:

```
health = 100 - w1*anomaly - w2*drift - w3*missing - w4*instability
```

with each penalty "an EWMA over a rolling window, bounded, so health moves smoothly and recovers",
clamped to `[0, 100]`; drift by **Theil–Sen, not OLS**, "robust to the outliers that are, by
definition, everywhere in this data, and it yields a confidence interval for free"; and a **hard
honesty rule** that gets its own bold paragraph: report "*time to threshold under a
linear-continuation assumption, with a confidence interval*, and label it as exactly that. **Never
output a predicted failure date.** You have no failure-history data to validate one, and a MoES judge
will ask what it was validated against."

### 1. Per variable, because a station is not one instrument

§12.3 is explicit — "per **variable**, not just per station — a station can have a healthy barometer
and a dying hygrometer" — and it is the operational point. A single station-health figure averages a
failing hygrometer against two working sensors and produces a number that says "somewhat fine", which
is the least actionable thing the system could emit. Aggregation to station level is §12.4's trust
score, a separate item with its own weighting question.

### 2. Theil–Sen with Sen's distribution-free interval, computed here rather than imported

scipy is **not a dependency of this project** and is not being added for one estimator, exactly as
ADR-0033 declined to add it for one exact test and ADR-0037 declined to add `shap` for a TreeSHAP that
LightGBM already computes. The median of pairwise slopes and Sen's order-statistic interval are a few
lines of numpy, and implementing them here keeps §3's zero-runtime-budget constraint intact.

The interval is the reason §12.3 names this estimator, and it is load-bearing downstream: TM-06
requires "drift slope CI excludes zero" before a drift is called real. An estimator without an
interval could not express that at all, which is why OLS is refused rather than merely discouraged.

### 3. The penalties are EWMAs so that health *recovers*

A sensor that misbehaved last week and has been clean since must climb back. A cumulative count cannot
express that; an EWMA can, and §12.3 asks for one. Each penalty is bounded before weighting, so no
single term can drive health negative on its own, and the total is clamped to `[0, 100]` after. Health
is therefore a trajectory rather than a ratchet, which is what makes "health trajectory" a usable
input to the risk level at all.

### 4. There is no failure date, and the type makes it impossible rather than discouraged

This is the decision with teeth. `DegradationOutlook` carries `hours_to_threshold` with a low and a
high bound and a `basis` string naming the assumption; it has **no date field and no constructor that
could produce one**. The prohibition appears in §12.3, in §20.1's refusal list and in `CLAUDE.md`'s
binding constraints — three places, which is a fair measure of how easily it gets violated by someone
trying to be helpful in a UI.

A test asserts the output exposes nothing date-shaped. Keeping the rule as prose in three documents
while a dataclass carries a `predicted_failure_date` field is how this fails.

`hours_to_threshold` is `None` when the slope's interval spans zero: there is no trend to extrapolate,
and extrapolating one anyway is precisely the overclaim the rule exists to stop.

### 5. `DegradationRisk` stays in the engine, not in `schemas/common.py`

`app.schemas.common` feeds the OpenAPI document frozen at P0, and `make contract-verify` gates on it
byte-for-byte. A new enum there risks changing the published schema as a side effect of an engine
item — a contract change arriving through the back door. It lives in `app.engine.health` until P7
deliberately exposes it through the API surface, with an ADR.

### 6. Risk is `LOW / MEDIUM / HIGH`, and the interval is what promotes it

Per §12.3: drift slope **and its CI**, anomaly frequency trend, and health trajectory. A slope whose
interval includes zero cannot raise risk on its own however large the point estimate — the same
discipline as decision 4, one level up. TM-06 is the test.

**Consequences.** `backend/app/engine/health.py` joins the engine surface and its 90% floor, emitting
per-variable health, its penalty decomposition, the Theil–Sen slope with interval, a risk level and a
labelled outlook. `docs/TESTING_MATRIX.md` TM-06 moves to GREEN and TM-05's outstanding maintenance
half is satisfied. §12.4's trust score, which aggregates this to station level, is a later item.
---

## ADR-0042 — §13's corrector: refusal is the default, and two-sidedness is a mode you must ask for

**Date:** 2026-09-15 (P6, ROADMAP §13.1, §13.2)

**Context.** §13 is "confidence-gated correction": three independent estimators fused by inverse-MSE
weighting, then a gate that either auto-corrects or routes to manual review. This ADR covers §13.1 and
§13.2. §13.4's benchmark against five named baselines is a separate runner with its own
pre-registration, and §13.3's audit trail is database and API work at P7.

### 1. The gate's default is refusal, and every unmet condition routes to review

§13.2 states the rule with its own emphasis: "ELSE route to manual_review queue — **DO NOT
auto-correct**." That is not only about the three named conditions failing. An estimator that could not
be computed, a missing health input, a prediction interval that could not be formed — every one routes
to review rather than auto-correcting on partial evidence.

This is the inverse of how such code usually fails. The tempting implementation computes a confidence,
compares it to a threshold, and auto-corrects when the comparison happens to pass; absent inputs then
silently become zeros and the comparison passes for the wrong reason. Here the auto-correct branch is
reached only when **every** condition is affirmatively satisfied, and TM-14 is the test.

### 2. Two-sided smoothing is a mode, and the safe one is the default

§13.1's second estimator "uses *both* sides when correcting historical data; forecast-only when
streaming". Getting that backwards is the single most damaging error available in this module: a
streaming correction that quietly averages over the following hours has used the future, and every
benchmark number computed from it is inflated in a way nothing downstream would reveal.

So the mode is an explicit argument and the **default is forecast-only** — the restrictive one. A
caller correcting a historical archive must ask for two-sided deliberately. A default that leaks is a
default that will eventually ship.

### 3. Inverse-MSE weights come from clean validation data, never from the row being corrected

§13.1: "Fuse by inverse-MSE weighting, where each estimator's MSE is measured on clean validation
data." The weights are an input supplied by the caller from `val`, not fitted here and never
re-estimated per row. Fitting them on the row being corrected would be choosing whichever estimator
best matches the value we already suspect is wrong — a circularity that would look like accuracy.

### 4. The interval is empirical, and the raw value is never touched

§13.2: "prediction_interval ← empirical residual quantiles of the fused estimator on val." Empirical
quantiles rather than a Gaussian assumption, because §10.3 already established that the residual
distributions here are not normal and that assuming otherwise is what a robust estimator exists to
avoid.

§13.3: "Raw is **never** mutated." The corrector returns a correction *beside* the raw value and does
not modify the frame it was given. A test asserts the input is unchanged, because that is the property
a future refactor is most likely to break while every other test still passes.

### 5. The multivariate estimator is why the ensemble is worth having, and §12.2 is what aims it

§13.1's third estimator regresses the suspect variable on the other two plus lags, and its rationale is
the physics §10.4 already uses for detection: "Powerful precisely because a single-sensor fault leaves
the others intact: if T is bad but P and RH are good, `e` and the recent trajectory reconstruct T."

That makes §12.2's attribution the natural input — it says *which* sensor is suspect, so the other two
can reconstruct it. The corrector therefore takes the suspect variable as an argument rather than
guessing it, and the two components stay separately testable.

### 6. The thresholds are inputs now, and must be **derived** at the benchmark

§13.2: "Thresholds `tau` are chosen on val by fixing an acceptable correction error budget, **not by
eyeballing**." No such budget can be fixed before the estimators have been measured, so they are
declared inputs with stated provisional values here, and §13.4's benchmark is where they are derived
from an error budget on `val`.

Registered now so the derivation is owed rather than assumed: if the shipped thresholds are still the
provisional ones when §13.4 reports, that is a defect to be recorded, not a detail to pass over.

**Consequences.** `backend/app/engine/correction.py` joins the engine surface and its 90% floor,
emitting a fused estimate, an interval, a confidence and an auto-correct-or-review decision per row.
`docs/TESTING_MATRIX.md` TM-14 moves to GREEN. §13.4's benchmark and §13.3's audit trail follow.


---

## ADR-0043 — §13.4's correction benchmark: everyone gets the same hole, and abstaining is not winning

**Date:** 2026-09-16 (P6, ROADMAP §13.4)

**Context.** §13.4: "Report MAE and RMSE **per fault type per severity band** against
last-value-carried-forward · linear interpolation · rolling median · **KNN imputer** · **MICE
(`IterativeImputer`)** · SkyGuard ensemble. Beating MICE and KNN by measurement is a far stronger
claim than using them. Include the coverage of the prediction interval... a calibration check most
teams never think to run."

§2 already fixes the stake: "MICE / KNN imputation are **baselines to beat** in the correction
benchmark (§13.4), **not the core correction method**." That is a claim this benchmark either
substantiates or refutes, and it has to be able to refute it.

A first draft of this ADR was written at the end of the previous session and never appended. Before
appending it, its claims were checked against the scenarios and the corrector as built, and four
things it did not account for changed the protocol. They are folded in below rather than left for the
run to discover:

* **The row mix is lopsided.** Across the 10 test stations, `CALIBRATION_OFFSET` windows cover
  32,943 hours; every other fault type together covers under 5,000. Anything pooled over rows is a
  calibration-offset number.
* **Windows are long.** Median hours per window on `val`: `CALIBRATION_OFFSET` 155, `DRIFT` 11,
  `FROZEN` 8. `SPIKE` and `DROP` are single hours.
* **The ensemble needs every estimator and every lag.** `correct` routes a row to review unless all
  three estimators spoke (ADR-0042 decision 1), and Channel C's forecast is `None` unless *every* lag
  in `LAG_HOURS = (1, 2, 3, 6, 12, 24)` was observed. Inside a masked window, `lag_1h` is masked from
  the second hour on.
* **`COMMUNICATION` labels carry no variable** — the outage takes all three.

### 1. Ground truth is the un-injected value; the label decides what is masked and what is scored

FaultLab injects into a copy of the clean record, so `data/raw` at the same `(station, time)` **is**
the truth. The runner joins it rather than reconstructing anything.

For every label, the cells `[t_start, t_end]` of its `variable` are masked, and those cells are the
scored rows. A `COMMUNICATION` label (`variable` null) masks and scores all three variables. A cell
whose `data/raw` truth is itself null — a real gap in the source record — is masked but not scored;
there is nothing to score it against.

Only labelled cells are scored. Including clean rows would swamp the table with cases where every
method trivially returns the observed value — a table that looks precise and distinguishes nothing.

### 2. Every method sees the same information, and the suspect value is masked for all of them

KNN and MICE are **imputers**: they reconstruct a value that is absent. SkyGuard's ensemble, left
alone, would instead see the faulted reading. Comparing those two directly is not a comparison — one
method has an input the other does not, and which way that cuts depends on the fault.

So **every labelled cell in the scenario is masked for every method, SkyGuard included**, and each is
asked to fill the same holes from the same surrounding record. The methods, fixed now:

| Method | Definition |
|---|---|
| last value carried forward | the most recent unmasked value of the variable; none before the first |
| linear interpolation | in time between the nearest unmasked values either side; no extrapolation |
| rolling median | median of unmasked values within ±12 h — **identical to the ensemble's own `local` estimator**, so this row shows what the other two estimators add |
| KNN | `sklearn` `KNNImputer` at its defaults, per station, on the masked scenario frame |
| MICE | `sklearn` `IterativeImputer` at its defaults with `random_state=BENCHMARK_SEED`, same frame |
| SkyGuard | `correction.correct(..., smoothing=TWO_SIDED)`, scored on `fused` whatever the gate decided |

KNN and MICE read `temperature`, `pressure`, `humidity` and the hour-of-day and day-of-year sine and
cosine, each **standardised on the station's unmasked values** and inverted afterwards. Without that,
`KNNImputer`'s unscaled distance is a pressure distance, and the result would measure an
implementation slip rather than the method. Defaults otherwise, for Channel C's reason: there is no
clean labelled set to tune against that is not also the benchmark.

Channel C is fitted on the station's `data/raw` record and routed out-of-fold, as `bench_channels`
already does. KNN and MICE fit transductively on the masked scenario record of the same station. The
two draw on the same station's clean history: Channel C loses its held-out block plus a 168 h purge,
while KNN and MICE lose only the masked cells, so no method is fed information the others lack.

### 3. The comparison runs in **historical** mode, decided now, with the streaming cost beside it

Linear interpolation is inherently two-sided; it has no forecast-only form. Rolling median and
SkyGuard both have a mode (ADR-0042 decision 2). Pairing forecast-only SkyGuard against two-sided
interpolation would understate SkyGuard; pairing two-sided SkyGuard against trailing-only baselines
would flatter it. Either is arguable **after** seeing the numbers, which is precisely why it is settled
here.

**Every method runs two-sided**, the regime §13.1 calls "correcting historical data", and the table is
labelled as that. **The forecast-only SkyGuard row is reported beside it**, outside the ranking, so the
cost of streaming is visible rather than hidden — the discipline §11.2 imposed on the guard.

### 4. Abstaining is reported, and the ranking is only over rows every method answered

Several methods can return nothing for a cell: carried-forward before the first value, interpolation
at an edge, rolling median in the middle of a window longer than 24 h, and the ensemble wherever its
quorum fails. A method scored only on the rows it chose to answer can win by declining the hard ones.

So per cell the table reports, for every method: rows scored, **answer rate**, and MAE / RMSE over the
rows it answered. **The ranking uses only the common rows** — those every primary method answered —
with their count shown. A cell with no common rows is marked as such and not ranked. KNN and MICE
answer every row by construction; that is their property, and it is shown, not normalised away.

### 5. Per fault type per severity band, and never pooled over rows

§13.4 asks for the breakdown, not a headline. Any summary line is a **mean over cells**, never an MAE
pooled over rows: with calibration-offset windows at 87% of scored hours, a pooled figure would rank
the methods on one fault type and present it as all nine.

### 6. Prediction-interval coverage is measured against 90%, and under-coverage is the finding

The interval is `fused + (q05, q95)` of the fused estimator's residuals, so its nominal coverage is
90%. Coverage per cell is the fraction of SkyGuard-answered rows whose truth lies inside it.
Over-coverage means the interval is wider than it needs to be; **under-coverage means the system is
overconfident**, which is the direction that matters. Reported as measured, never tuned to look right.

### 7. Weights, interval and gate come from `val`, by rules fixed here, and apply unchanged to `test`

ADR-0042 decisions 3 and 6 left these owed. All are measured on the `val` scenarios, pooled over
stations, **per variable**.

**Weights and interval.** Rows outside every label and its 24 h lag reach are clean. One clean row in
every 49 is masked — far enough apart that no masked row sits in another's ±12 h window or 24 h lags
— and the three estimators are asked for it. Inverse-MSE weights come from their errors; `(q05, q95)`
from the fused residuals under those weights.

**Registered expectation:** that interval is learned on isolated one-hour holes, so it should
**under-cover** on long windows. If it does, that is reported, not repaired by widening it on `test`.

**Thresholds are per variable.** The shipped `_MAX_SPREAD = 1.0` is one number applied to degrees,
hectopascals and percent — a unit error of the same kind the multivariate estimator had before a test
caught it (ADR-0042). It is recorded as a defect in ADR-0042's provisional values and replaced.

**`tau_width` is not a per-row quantity.** `residual_quantiles` is one pair per call, so the width test
admits a variable's every row or none. The rule for each variable, registered before any of it runs:

> Over the SkyGuard-answered labelled rows of `val`, choose the **largest** `tau_spread` from the
> distinct observed spreads such that the rows it auto-corrects number at least 30 and have an MAE no
> worse than the **best baseline's** MAE on those same rows. `tau_width` is set to that variable's
> interval width. If no `tau_spread` qualifies, the variable auto-corrects nothing: `tau_width` is set
> below its width, and the result is reported as a finding.

Largest, because an unnecessarily tight gate sends work to humans for no accuracy gain. Bounded by the
best baseline — the lowest MAE among the five on those rows — because a corrector that auto-corrects
worse than linear interpolation has no business auto-correcting at all. The floor of 30 rows is an
input, not a measurement: it stops a single lucky row from setting the threshold. Derived on `val`,
applied unchanged to `test` — the discipline ADR-0032 had to learn once for the guard.

**The health threshold is not derived here, and that is stated rather than passed over.** An error
budget has nothing to say about sensor health. The benchmark supplies **oracle health from the
labels**: a companion is 100 at a row no label covers and 0 where one does. The gate rows are
therefore an upper bound on the health condition's behaviour, labelled as one. `_MIN_SENSOR_HEALTH`
stays provisional, and remains named debt in ADR-0042's list rather than being quietly retired.

### 8. Registered expectations, including the two that would hurt

SkyGuard should beat carried-forward and interpolation on single-hour faults; those are weak, and
beating them proves little. **MICE and KNN are the real test.**

**The ensemble, as built, is a one-hour corrector.** From the second hour of a masked window Channel C
has no `lag_1h`, so the quorum fails and the ensemble abstains. Expect its answer rate near 100% on
`SPIKE` and `DROP` and close to one row per window everywhere else — near zero on
`CALIBRATION_OFFSET`, where KNN and MICE answer everything, and zero on `COMMUNICATION`, where no
companion survives for the multivariate estimator. That is a property of the design, found by reading
it, and the table is where it becomes a number.

If MICE or KNN beats the ensemble on the common rows of some fault type or severity band, **that is
reported as measured**, and §2's "baselines to beat" becomes a claim this project has refuted about
itself rather than one it asserts.

Neither result is grounds to re-specify the ensemble within this run. A gap-filling mode — a recursive
forecast, say, that lets the quorum survive a long window — would be new work under its own ADR,
measured afterwards by this protocol unchanged. ADR-0030 refused to change its protocol when every
channel was put at risk of removal; the answer there was to report the result and keep the protocol.

**Consequences.** `backend/app/eval/imputation.py` holds the five baselines and the masking,
`scripts/bench_correction.py` and `make bench-correction` produce the `test` table and the `val`
derivation, and the derived per-variable thresholds, weights and interval replace ADR-0042's
provisional values in `engine/correction.py`. The run owes a byte-for-byte reproduction like every
other measured artefact here.

**Correction, before the first run (same day).** Decision 2's *reason* for standardising was wrong,
and a test written to defend it showed so. `KNNImputer`'s `nan_euclidean` distance works on
differences, so pressure's offset near 1000 hPa never entered it, and pressure's *spread* in hPa is
comparable to temperature's in °C: on the fixture built to show a "pressure distance", unscaled KNN
imputed better than scaled. The decision stands for the reason that does hold. Unscaled, each
column's weight is set by the units it is recorded in, which is an accident rather than a choice.
The four clock columns, spanning ±1, would be all but ignored, and the same weather recorded in
pascals would choose different neighbours than in hectopascals. Standardising is the neutral
weighting. The test now asserts that property, unit invariance, and fails when the standardisation
is removed. No number existed when this was found, so the protocol is unchanged and still
pre-registered.

**Second correction, before the first run (same day).** Decision 5 kept §13.4's cells as fault type
× severity band, and a `COMMUNICATION` cell would then pool temperature, pressure and humidity errors
into one MAE: degrees, hectopascals and percent averaged together, the same unit error decision 7
found in the gate. **Cells are therefore variable × fault type × severity band**, and the summary is a
mean over cells *per variable*. This refines the breakdown §13.4 asks for rather than departing from
it, and it was settled while writing the runner, before any number existed.

---

## ADR-0044 — §13.4 measured: the ensemble is a one-hour corrector, and the offsets cannot be ranked at all

**Date:** 2026-09-16 (P6, ROADMAP §13.4)

**Context.** The first run of ADR-0043's protocol, `benchmarks/results/20260915T194502Z-correction.json`.
Every figure behind this record is in that file and is deliberately not restated here (§14.6). This
ADR records what the numbers mean and what was done about them, and it changes nothing in the protocol.

### 1. The registered expectation held: the ensemble answers the first hour of a gap and nothing after

In every cell with multi-hour windows, the ensemble's answered rows are one per window. Single-hour
faults (`SPIKE`, `DROP`) are answered in full. `COMMUNICATION` is never answered, because no companion
survives for the multivariate estimator and Channel C loses its lags. This is ADR-0043 decision 8's
expectation, now measured rather than read off the design.

### 2. Every `CALIBRATION_OFFSET` cell is unranked, and not only because of the ensemble

FaultLab's offsets run to the **last hour of the record**: a miscalibrated sensor stays wrong until it
is serviced. Linear interpolation has no value on the far side and, under ADR-0043's no-extrapolation
rule, answers none of those rows. By decision 4 the cells have no common rows and are not ranked.
Offsets also overlap across severity bands at the same station, so some windows open inside another
window and even the ensemble's first hour is masked. The largest fault type by hours therefore has no
ranking. That is reported as it stands. Relaxing interpolation or the common-row rule after seeing it
is exactly what the protocol exists to forbid.

### 3. Where the methods can be compared, the ensemble leads on every variable, over very few rows

On common rows, the ensemble wins the most cells for temperature and pressure and has the lowest mean
over cells for all three variables. Linear interpolation is close behind on humidity and wins more
humidity cells than the ensemble does. **KNN and MICE lose to the ensemble and to plain interpolation
almost everywhere**, so §2's "baselines to beat" is substantiated. The margin is carried by a
comparison that is unfair to them in a way §2 already names: they see the same row's companions and
the clock, not the temporal neighbours. That is the formulation ADR-0043 fixed before the run, and it
stays.

**The comparable rows are few**: at most one per window per station, so a single cell's ranking is not
individually reliable. No significance test was registered, and none is added after the fact to
dress the ranking up. The honest reading is the direction across cells, not any one cell.

### 4. The spread limit barely filters, and the multivariate estimator is why

The weights measured on clean `val` probes put almost all of the fusion on Channel C's forecast, a
little on the local median, and next to nothing on the multivariate estimator, which is the least
accurate of the three by a wide margin. Inverse-MSE weighting is doing its job there.

But §13.2's spread is max minus min across the estimators, so the least accurate one sets it. Spread
therefore says little about whether the *fused* value is right. Decision 7's rule, applied as
registered, selected a limit that admits almost every row the ensemble answers, and on `test` the gate
auto-corrects nearly all of them. The results file does not separate the few it holds back by
cause, spread or oracle health, so no claim is made about which.

This is recorded as a finding about §13.1's third estimator and §13.2's spread definition, not
repaired in this run. Two remedies are available, each its own work under its own ADR and each to be
measured by ADR-0043 unchanged: a multivariate estimator that earns its place, or a spread weighted
the way the fusion is.

### 5. The interval did not under-cover the way decision 6 expected, for a reason that limits the finding

Decision 6 expected an interval learned on isolated one-hour holes to under-cover long windows. It
could not be tested: the ensemble never answers past the first hour, which is precisely an isolated
hole. Coverage on the rows it does answer is reported per cell. Whether the interval survives a long
gap is untestable until a gap-filling mode exists.

**Consequences.** `engine/correction.py`'s `MAX_SPREAD` and `MAX_INTERVAL_WIDTH` are replaced by script
from `results.derivation`, and a test now fails if the engine and the newest committed derivation
disagree. `_MIN_SENSOR_HEALTH` stays provisional, named debt as ADR-0043 decision 7 said. The run owes a
byte-for-byte reproduction of `results` at a later commit.

---

## ADR-0045 — §12.1 stage 2 against the tree: the protocol, fixed before the model exists

**Date:** 2026-09-16 (P6, ROADMAP §12.1)

**Context.** §12.1: "**Stage 2 (if time): supervised LightGBM multiclass** trained on FaultLab labels.
Report the confusion matrix on the sealed test set and compare against Stage 1. If the tree wins, ship
the tree — and say that you measured it." ADR-0039 decision 5 already made the tree the incumbent. This
ADR fixes what "beats" means, on which rows and by which test, while no stage-2 number exists.

Facts checked before writing, from labels rather than from any classifier. All three suites carry the
same nine stations and cover the same four years with different injections (`dev` seeds 1000–1091,
`val` 2000–2091, `test` 3000–3091). `dev` is §9.3's "free use during development". On single-type fault
rows the classes are very unequal: calibration offsets outnumber spikes, drops and multivariate faults
by well over an order of magnitude in both `dev` and `test`. Rows covered by two different fault types
are rare.

**Correction to ADR-0043's context.** It says "the 10 test stations". There are **nine**; the count was
read from a file listing that included the suite's JSON files. No figure in ADR-0043 or ADR-0044 came
from that count: every number in the results files is computed from the data.

### 1. The question is "given a fault, what kind?", so only fault rows are classified

Root cause is asked of a row that has already been flagged; §11.3's narrative and §15's alert both take
it as a property of an alert. So the comparison runs on **labelled fault rows** whose labels agree on one
fault type. A row covered by two different types has no single right answer; it is excluded and the count
is reported. `MULTIVARIATE` (FaultLab's spelling) is scored as `MULTIVARIATE_INCONSISTENCY` (§12.1's), the
one mapping ADR-0039 noted between the two enums.

The tree's behaviour on **clean** rows is reported as context, since ADR-0039 decision 4 asks for its
`UNKNOWN` rate on the clean record too. It is not part of the comparison. Stage 2 is never asked about a
clean row, because it would have no clean class to answer with.

### 2. Stage 2 learns on `dev`, nothing is selected on `val`, and `test` decides

Stage 2 is fitted on `dev`'s single-type fault rows, pooled over stations. **Nothing is tuned.** LightGBM
runs at its published defaults, seeded and deterministic, for Channel C's reason: there is no labelled set
to tune against that is not also a benchmark. The single registered departure is `class_weight=
"balanced"`, fixed now, because decision 4's metric weights every class equally, and an unweighted fit
would learn to say "calibration offset" and be right most of the time for no useful reason.

`val` is scored by both classifiers as a second out-of-sample look, so a result that appears only on
`test` is visible as such. It is never used to choose anything.

§9.3 marks `test/` "Opened ONCE, at Phase 7". This project reads that the way ADR-0015 decision 6 and ADR-0018 decision 1 already do: the seal makes a *changed* suite detectable, and the rule that matters, nothing chosen by looking at `test`, is enforced by what the runner fits and where. Here that is nothing at all: stage 2 is fitted on `dev`, and no choice depends on `val` or `test`.

### 3. Stage 2 reads the feature library and the channel evidence; the tree reads what it always read

Stage 2's inputs are the §10.3 feature frame's numeric columns plus the five channel scores, with station
identity and raw timestamps excluded; the cyclic clock features stay. The tree reads the observations,
`sigma_r` from each suite's `MANIFEST.json` (the same scale FaultLab injected against, ADR-0039 decision 3)
and Channel D's score. Channels are fitted per station on `data/raw`, as every runner here does.

The asymmetry is deliberate and is §12.1's own: stage 2 gets labels and every feature. The comparison asks
whether that buys anything over nine auditable rules.

### 4. Macro-F1 over the nine classes, with `UNKNOWN` a miss rather than a free pass

The primary metric is **macro-F1** over the nine fault classes on `test`. Macro, because a
row-weighted figure would be a calibration-offset score.

The tree's `UNKNOWN` counts against recall for the row's true class and is not a prediction of any class,
so it cannot lift precision either. Abstaining is not winning, as ADR-0043 decision 4 put it. Beside it,
always: both confusion matrices (the tree's with an `UNKNOWN` column), per-class precision, recall and F1,
the tree's `UNKNOWN` rate, and the tree's accuracy on the rows it did answer. A tree that is right when it
speaks and silent too often is a different object from one that is simply wrong, and one figure hides which.

### 5. "Measurably beats" is a bootstrap over fault windows, one-sided, decided now

Rows inside one fault window are not independent: a classifier that reads a drift correctly reads most of
its hours correctly. So the difference **stage 2 minus tree** in macro-F1 is bootstrapped over **fault
windows**: labels resampled with replacement, each carrying its rows, both classifiers scored on the same
resample. A row covered by several windows of the same type belongs to the earliest. 2000 resamples,
seeded with `BENCHMARK_SEED`.

**Stage 2 ships only if the lower bound of the one-sided 95% interval is above zero.** Otherwise the tree
ships, and this is reported as the measured result §12.1 asks to be said out loud. The difference, the
interval and the per-class table are reported whichever way it goes, so a reader can see how much the
verdict rests on.

### 6. Registered expectation, and the limit on what a win would mean

**Stage 2 is expected to win on `test`.** It learns from the same injectors that produced `test`, and nine
untuned rules are unlikely to match a supervised fit on in-distribution data. If it wins, the win is
**in-distribution on synthetic faults**, and that is written beside it. There is no real-label check of
root cause to run: §14.4's NOAA flags say that an observation is bad, not which of the nine kinds of bad it
is. The tree keeps an advantage no test here measures: it needs no labels and can say `UNKNOWN` on data
unlike anything it was built from.

If the tree wins, or stage 2's lead is not significant, the tree ships and nothing is re-specified to
rescue stage 2 — the discipline ADR-0030 and ADR-0043 already set.

### 7. What ships if stage 2 wins

If decision 5 is met, stage 2 becomes the root-cause classifier for flagged rows. The tree stays in the
engine as the label-free path: on data unlike FaultLab's, and as the auditable account an operator can read
beside the model's answer. The API contract is untouched either way: both emit `RootCauseType`, and neither
changes the frozen OpenAPI.

**Consequences.** `backend/app/engine/root_cause_model.py` holds stage 2 (engine floor, `mypy --strict`).
`backend/app/eval/root_cause_eval.py` holds the row truth, the confusion matrices, macro-F1 and the window
bootstrap. `scripts/bench_root_cause.py` and `make bench-root-cause` produce the results file, which owes a
byte-for-byte reproduction.

---

## ADR-0046 — §12.1 measured: stage 2 ships, and the tree is blind to three of its nine classes

**Date:** 2026-09-18 (P6, ROADMAP §12.1)

**Context.** The first run of ADR-0045's protocol, `benchmarks/results/20260918T144706Z-root_cause.json`.
Every figure behind this record is in that file and is deliberately not restated here (§14.6). This ADR
records what the numbers mean and what follows from them. It changes nothing in the protocol.

### 1. Decision 5 is met: stage 2 ships, and the result is in-distribution

On `test`, the one-sided lower bound of the window bootstrap on stage 2's macro-F1 lead is above zero,
comfortably rather than marginally, and the runner wrote `ships: stage2` mechanically. `val` shows the
same direction with a bound that also clears zero, so the result does not appear only on `test`.
This is decision 6's registered expectation, and decision 6's limit applies unchanged: the win is
**in-distribution on synthetic faults**, scored on suites produced by the injectors stage 2 was trained
on, and no real-label check of root cause exists to run.

### 2. The tree never predicts `DRIFT` or `MULTIVARIATE_INCONSISTENCY`, and barely `NOISE`

The tree's confusion matrix has an empty column for both classes on both suites. Two of nine classes
scoring zero F1 caps the tree's macro-F1 before any other class is counted, so a large share of stage 2's
lead is these two columns rather than better discrimination among classes the tree can reach. That is
written beside the verdict because it changes what the verdict means: the tree is not a weaker
classifier over nine classes, it is a classifier over seven. It is very nearly one over six: it names
`NOISE` on a handful of rows, and almost never on a `NOISE` row. Drift rows go mostly to
`CALIBRATION_OFFSET`, which is a plausible confusion (a slow drift that has already accumulated looks
like an offset), and noise rows scatter across the single-hour classes.

The rules exist (ADR-0039), so this is a finding about how they meet FaultLab's injections, not a
missing branch. Which conditions fail to fire is not diagnosed here: the results file records outputs,
not which rule declined. Repairing the rules after seeing `test` is the re-specification ADR-0045
decision 6 forbids. Any change to them is new work under its own ADR, measured by ADR-0045 unchanged.

### 3. Where the tree answers, it is not uniformly worse

On the classes it can reach, the tree's recall on `SPIKE` and `DROP` is higher than stage 2's, at a much
lower precision: it over-names single-hour faults. On `MISSING` and `COMMUNICATION` both classifiers are
near perfect, as expected for faults defined by absence. Stage 2's clearest gains are on
`CALIBRATION_OFFSET`, the largest class, where the tree's `UNKNOWN` answers concentrate, and on the two
classes of section 2. The per-class table is the reading to take, not the macro figure alone.

### 4. On clean rows the tree names a fault most of the time, which fixes where it may run

Reported as context under ADR-0045 decision 1: on clean `val` and `test` rows, the tree names a fault
type on a large majority of them. That is not a defect in a root-cause stage. It answers "given a fault,
what kind?", and a clean row has no answer to give. But it rules out ever running either classifier
ungated. **Root cause is attached only to rows the fused detector has already flagged**, which is how
§11.3's narrative and §15's alert already take it. P7's wiring must enforce that, not assume it.

### 5. What ships

Per ADR-0045 decision 7: stage 2 (`engine/root_cause_model.py`) is the root-cause classifier for flagged
rows. The tree (`engine/root_cause.py`) stays as the label-free path and as the account an operator can
read beside the model's answer. Where the two disagree, both are shown; the tree's `UNKNOWN` is an answer,
not a gap to hide. Neither changes the frozen OpenAPI. Nothing in `backend/app` calls either classifier
yet: attaching them to alerts is P7, together with section 4's gating.

**Consequences.** §12.1 is closed at P6 with stage 2 shipping. The run owes a byte-for-byte reproduction
of `results` at a later commit. The tree's blind classes are carried as a named follow-up, not
repaired.

---

## ADR-0047 — §12.4's trust score: conclusive evidence alone can zero it, and nothing here is measured

**Date:** 2026-09-18 (P6, ROADMAP §12.4)

**Context.** §12.4 gives two formulae and one presentation rule:

    observation_trust = 100 − anomaly_penalty − missingness_penalty − inconsistency_penalty − degradation_penalty
    station_trust     = weighted aggregate over recent window and per-variable health

"Present it as a **product-level reliability index**, explicitly not a scientific standard." It leaves
every penalty's definition and weight open. The frozen contract (`schemas/inference.py`, `TrustScore`)
already fixes the output: two integers in `[0, 100]`, `observation` and `station`, and its docstring
says trust "is not the anomaly score inverted". §17.2 lists the trust score in P6's row. It had no
checkbox in STATE until 2026-09-18, which is how "5 of 6" came to be reported for a phase of seven.

Written before the module and its tests, as every prior §12 and §13 decision was.

### 1. Each penalty is a weight times a term in `[0, 1]`; the sum is clamped, then floored

`observation_trust = floor(clamp(100 − Σ wₖ·tₖ, 0, 100))`. The **floor** is deliberate: rounding to
the contract's integer can only ever lower trust, never overstate it. Every term and every weight is
returned beside the total, as §12.3's `HealthReport` does, so a displayed trust can always be taken
apart into its causes.

### 2. The four terms, and why three of them weigh the full scale

The organising rule: **a term whose evidence is conclusive about this observation may zero trust on
its own; a term that is only circumstantial may not.**

* **Anomaly — `calibrated_probability`, weight 100.** It is the only number this project may call a
  probability (ADR-0034), so the penalty has a meaning a raw score could not give it: a row the
  detector puts at even odds of being a fault has lost half its trust. The raw fused score is never
  used here; it is an anomaly score, and pricing it in points would be exactly the conflation §11.1
  forbids. **An unscored row (`None`) takes the full penalty**: an observation the detector could not
  vouch for is not vouched for, which is ADR-0042's refusal-by-default applied to trust.
* **Missingness — the fraction of T, P and RH flagged `MISSING`, weight 100.** An observation with
  every measured variable absent carries nothing to trust. One absent variable of three costs a third.
* **Inconsistency — the mean over T, P and RH of each variable's Layer-0 severity, weight 100.**
  `ERRONEOUS` counts 1: a range violation or `Td > T` is a physical impossibility, not a suspicion.
  `INCONSISTENT` and `DOUBTFUL` count one half: the contract defines them as weaker than erroneous,
  and Layer 0 does not emit them today, so the half is a declared input rather than a tuned one.
  `GOOD` and `MISSING` count 0 here; `MISSING` is priced once, by the term above.
* **Degradation — one minus the lowest §12.3 health among the three variables, weight 25.** A
  degrading sensor can still read correctly *now*, so this is circumstantial and must not zero trust
  alone. The weakest variable is used, not the mean, because an observation is only as reliable as its
  worst sensor. It overlaps the anomaly term, since health contains an EWMA of past anomaly flags, and
  the cap is what keeps that overlap from dominating.

Three full-scale weights do not turn the formula into a minimum: terms still add, so partial evidence
from several sources compounds as §12.4's subtraction says it should.

### 3. Station trust is half recent observation trust and half mean per-variable health

`station_trust = floor(½·R + ½·H)`, where `R` is an EWMA of the window's observation trusts, using
§12.3's own half-life so the two indices forget at the same rate, and `H` is the **mean** of the three
variables' health. Mean rather than minimum here, deliberately unlike section 2: station trust is the
station-level summary §12.4 asks for. The per-variable view that §12.3 insists on stays available in
the health report itself and is not replaced by this number. **An empty window gives `R = 0`**: a
station with no recent observations has earned no recent trust.

### 4. What makes it correct, since nothing makes it accurate

No labels exist against which a reliability index could be validated. FaultLab labels faults, not
"how much a consumer should rely on this", and §14.4's NOAA flags do the same. So **no benchmark is
registered and no accuracy is claimed**, and the weights above are product inputs, marked as such in
the code (`threshold` markers, §14.6). What the tests fix instead are properties an index of this kind
must have:
- it stays in `[0, 100]`;
- a clean, complete, healthy, confidently-normal row scores the full 100;
- each term of conclusive evidence alone drives trust to 0;
- degradation alone cannot;
- more evidence of any kind never raises trust;
- station trust recovers as clean observations accumulate.

### 5. Engine-local, contract untouched

`backend/app/engine/trust.py` (`mypy --strict`, engine coverage floor) returns plain values that fit
`TrustScore`; `app.schemas` and the OpenAPI document are not modified. Computing trust per row in the
running service, and replacing the mock fixture's values, is P7's wiring.

**Consequences.** §12.4 closes P6's build items. Every UI and deck use of the number must carry
§12.4's wording, "product-level reliability index", and that is P8's to enforce in the tooltip.

---

## ADR-0048 — P6's phase-end review: a sign-blind estimator, a recovery hour called an offset, and an outlook facing the wrong way

**Date:** 2026-09-18

**Status:** Accepted. Resolves the three findings of P6's phase-end code review before the
`phase-6-green` tag, as ADR-0029 did for P4. **Supersedes ADR-0044 §4's reading of the
multivariate estimator**, and corrects the tree's side of ADR-0046. The fix design for finding 3 was
the human's choice among three offered: a fitted regression, over a signed-correlation patch or
deferral to P7.

**Context.** §22 requires a code review at every phase end. `engineering:code-review` is not
installed; the built-in `code-review` skill ran at high effort over `phase-5-green..HEAD`, as it did
for P4. It reported three findings. None was accepted on the review's word: each was reproduced by a
real call before any fix, and all three held.

### Finding 1 (medium) — the degradation outlook ignored the drift's direction

`health._outlook` measured the distance as `threshold − |current|` and the rate as `|slope|`, so a
residual at +3 drifting *back toward zero* was reported as reaching +5, when it would cross zero and
meet −5 instead. Reproduced on a noiseless line ending at +3 with slope −0.1 per hour: the outlook said
20 hours where linear continuation gives 80. The fix measures toward the threshold on the side the
slope points to. Four direction cases are now tested, each with a hand-computed value, and a residual
already past the threshold still reports zero. §12.3's honesty rule is unaffected: this is still time
to threshold under linear continuation, never a date.

### Finding 2 (medium) — the hour a spike returns was classified `CALIBRATION_OFFSET`

The tree's spike rule needs a large change that reverses on the next sample. The *return* from a
spike is also a large change, and it does not reverse: the series is back to normal. So it fell to
`step`, and the cascade named it `CALIBRATION_OFFSET`. Reproduced: one spike at row 30 of a calm
series gave `SPIKE` on row 30 and `CALIBRATION_OFFSET` on row 31. In service, every spike alert would
have been followed by a false offset alert. The spike tests only ever inspected the spike's own row,
and ADR-0045's benchmark cannot see it, because a one-hour spike label does not cover the recovery
row. Fixed by recognising the return of an isolated excursion and excluding it from `step`; the
sustained-step test (TM-07) still holds. **`make bench-root-cause` is re-run** after the fix, because
the tree's outputs changed, and it owes a reproduction like any other run.

### Finding 3 (medium) — the multivariate estimator assumed every companion moves with the suspect

§13.1's third estimator averaged the companions' signed, standardised shifts and applied that to the
suspect variable. Humidity moves *against* temperature: warming at constant vapour pressure lowers
RH. Reproduced on AWS-001's real record: the estimate's hourly change correlated **negatively** with
true temperature's, while dT and dRH are strongly anti-correlated. The estimator predicted temperature
moving the wrong way. **ADR-0044 §4's reading, that the multivariate estimator is simply the least
accurate and inverse-MSE weighting rightly silences it, was measuring this defect in part**, and is
withdrawn until re-measured.

**The fix is what §13.1 literally says: "regress the suspect variable on the other two plus lags".**

1. **Target.** The suspect's deviation from its own trailing median over the preceding window (the
   same window `local_baseline` uses): `y(t) = x(t) − median(x[t−W, t))`. The anchor never includes
   the current value, so a fault in the suspect cannot feed itself.
2. **Features.** Each companion's deviation from its own trailing median over the same window, plus
   an intercept. The "lags" enter through the trailing medians. No further lag terms are added: the
   defect was the sign, and one change is measured at a time.
3. **Fit.** Ordinary least squares in numpy, **per station and per variable, on the clean record in
   `data/raw`**, where Channel C is fitted too. It is never fitted on a suite, so neither `val` nor
   `test` influences it. No new dependency.
4. **Estimate.** Anchor plus fitted deviation. It is `None` wherever the anchor or either companion
   deviation cannot be formed, and that routes the row to manual review as before (ADR-0042 decision 1).
5. **Smoothing.** The features are trailing in both modes, so the estimator is identical under
   `FORECAST_ONLY` and `TWO_SIDED`. That is a change: previously its anchor followed the mode. It is
   stated rather than hidden, and the local estimator still honours the mode.
6. **Wiring.** `correct()` takes the estimate from its caller as a series, as it already takes
   Channel C's forecast, because both need a fitted per-station model. The contract is untouched.

**Consequences.**
- **§13.4 must be re-run under ADR-0043 unchanged.** Every figure in the corrector's derivation can
  move — weights, interval and the derived gate thresholds — and the engine's `MAX_SPREAD` and
  `MAX_INTERVAL_WIDTH` are re-copied from the new derivation by script, as ADR-0044 did. The test
  pinning them to the newest committed derivation enforces that.
- The re-run owes a byte-for-byte reproduction.
- ADR-0044's other findings are re-read against the new run and corrected here if they no longer
  hold. They are not silently carried.
- P6's gate is read off the new run, not the old one.

### Measured after the fixes

Both runs were made on the fixed tree before its commit existed, so, like several predecessors, their
`git_sha` names the parent. Each owes a reproduction at the fix commit, which also repairs that
provenance.

**§12.1, `benchmarks/results/20260918T154231Z-root_cause.json`: the verdict is unchanged, `ships:
stage2`.** Stage 2's block is identical to before, as it must be, since it never reads the tree. The
tree changed in two directions, and both are reported:

- **On clean rows it names a fault noticeably less often.** That is finding 2's fix doing its job:
  recovery hours no longer become offsets.
- **Its macro-F1 on fault rows dipped slightly, and its `UNKNOWN` rate rose.** The loss is in
  `CALIBRATION_OFFSET` recall. Some true offset rows had been named correctly only because noise inside
  the window produced a spike-and-return whose return was read as a step. They were right for the wrong
  reason; they now fall through to `UNKNOWN`, which ADR-0045 counts as a miss.

This is not repaired: it is the honest cost of removing a false alarm, and changing the rules again
after seeing `test` is what ADR-0045 decision 6 forbids. ADR-0046's reading stands, including the
three near-blind classes; `NOISE` moved only marginally.

**§13.4, `benchmarks/results/20260918T154513Z-correction.json`.**

- **The multivariate estimator now earns weight.** Its inverse-MSE weight, measured on clean `val`
  probes, rose several-fold on every variable. ADR-0044 §4's reading that it was simply the least
  accurate estimator was mostly this defect, and **ADR-0044 §4 is superseded**.
- **The derived spread limit tightened on every variable**, since the spread was no longer set by a
  sign-blind estimator. The interval widths moved modestly. The engine's `MAX_SPREAD` and
  `MAX_INTERVAL_WIDTH` were re-copied by script from this run, and the pinning test passes against it.
- **ADR-0044 §§1–3 and §5 hold unchanged.**
  - The ensemble still answers one row per window.
  - Every `CALIBRATION_OFFSET` cell is still unranked.
  - The ensemble still has the lowest mean common-row MAE on all three variables.
  - The interval's long-gap coverage is still untestable.

**P6's gate, "correction benchmark beats ≥3 named baselines", read off this run.** The rule is stated
here, and it was settled *after* the numbers were seen. Both readings were therefore computed and both
are reported, so neither can be chosen for its answer.

- *Mean over ranked cells:* the ensemble's mean common-row MAE is below every one of the five
  baselines on all three variables. That is five of five.
- *Head-to-head by cell:* the ensemble beats rolling median, KNN, MICE and carry-forward in a majority
  of ranked cells on every variable. Interpolation is beaten on temperature and humidity but only ties
  on pressure. That is four of five.

The gate is met under either reading, with rolling median, KNN and MICE beaten under every reading
tried, on this run and on the pre-fix one. No significance test was registered for §13.4 and none is
added; the rows per cell are few (ADR-0044 §3). The claim is the direction, not a margin.

---

## ADR-0049 — the model bundle: pickle, a manifest outside the payload, and a refusal rather than a warning

**Date:** 2026-09-19

**Status:** Accepted. Opens P7 by moving the fit off the request path. Adds no dependency. Widens
`[tool.mypy] files` to cover `backend/app/services` on ADR-0017's precedent.

**Context.** Every channel separates `fit` from `score` (ADR-0020), and every benchmark does both on
every run. A service cannot. Fitting nine stations' five channels on start puts a multi-minute job in
front of the readiness probe; fitting per request puts it in front of every user. So the fitted state
has to become an artefact that is built once and loaded. `backend/app/services/registry.py` is that
artefact's reader and writer, and deliberately nothing else — it does not choose what to fit, and it
does not score.

**Decision 1 — pickle, not a hand-rolled encoding.** The fitted state is not uniformly serialisable.
Channels A and E hold plain floats; D holds a fitted robust covariance, B a scikit-learn
`IsolationForest`, C a set of LightGBM boosters. Only those libraries can write their own objects
faithfully, and a per-channel JSON encoding would be four more things to keep in step with four
upstream libraries — four places for the artefact to quietly stop being the model that was measured.
`pickle` is stdlib, so ROADMAP §1.1's no-new-dependency rule is satisfied without argument.

**What that commits us to, stated rather than discovered later.** Unpickling executes code. A bundle
is therefore built by our own training runner, on this machine, from data already in this repo, and
is never fetched from anywhere. This is why the module has no URL-shaped argument in it and why the
`load_bundle` call site carries the reasoning in a comment rather than a suppression.

**Decision 2 — the manifest lives outside the pickle.** The bundle directory holds `manifest.json`
beside `bundle.pickle`. The manifest's entire job is to be readable *before* anything is unpickled;
a field inside the payload could only be read by first performing the act it exists to authorise.

**Decision 3 — a version skew is refused, not warned about.** The manifest records the installed
versions of the four libraries whose objects end up inside the pickle, and `load_bundle` compares
them before reading the payload. A mismatch raises `StaleBundleError` naming every library that
moved, not just the first.

The reasoning is the same one that governs `sigma_r`: **the dangerous failure here has no symptom.**
A pickle read under a different scikit-learn either raises something unreadable from deep inside the
library, or — worse — reconstructs an object whose internals have been reinterpreted. The second case
still scores, still returns numbers in `[0, 1]`, still passes every boundedness check in
`ChannelOutput`. It is simply a different detector, and every number in `benchmarks/results/` has
silently stopped describing what is running. A warning would be read once and then filtered.

Only those four libraries are pinned. Pinning libraries the bundle does not contain would make the
guard fire on upgrades that cannot affect it, and a guard that cries wolf is a guard that gets
switched off.

**Decision 4 — `environment` defaults to the live environment, never to `{}`.** An empty mapping
compares equal to every environment, so an empty default would disable the staleness check for
exactly the caller who forgot to think about it. There is a test whose only job is to hold that
default in place.

**How it is verified.** The round-trip is asserted **exactly**, per channel, against the in-memory
channel that produced the bundle — a tolerance there would be a tolerance on "is this the model we
benchmarked?". All five channels are parametrised rather than one representative: A and E would
round-trip under almost any encoding, so a representative channel would be representative of the easy
case. The clean frame comes from `generate_series` rather than hand-built sinusoids, because ADR-0017
§4 recorded what an exactly periodic fixture does to these estimators.

**What this ADR does not decide.** What the training runner fits on, how a bundle is versioned across
runs, and what `GET /api/v1/models/status` reports are all open and land next in P7.

---

## ADR-0050 — the training runner: it composes the benchmarks' decisions, it does not restate them

**Date:** 2026-09-19

**Status:** Accepted. Answers the first two questions ADR-0049 left open. `make train` is wired;
`models/` is ignored.

**Context.** ADR-0049 built the bundle's reader and writer. This is what fills it. The danger is not
that the runner will fail — it is that it will *succeed* while fitting something subtly different
from what every benchmark in this repo measured. That bundle would load, type-check, score, serve,
and quietly invalidate `benchmarks/results/` without a single test going red. So the governing rule
is **compose, do not re-derive**: every decision about how the engine is fitted already exists in a
runner and an ADR, and `scripts/train_bundle.py` imports them rather than writing them again.

**What it reuses, and the trap each one avoids.**

1. **The channels and their seeds come from `bench_channels.CHANNELS`**, so the bundle holds the five
   channels the ablation table was computed over, constructed identically. A separate list would
   drift by one `random_state` and nobody would notice.
2. **The fit reads `data/raw/`** — `bench_channels.FIT_SOURCE`, the un-injected record — via
   `fit_channels`, called rather than copied. The trap here is the obvious-looking alternative: a
   runner written from the roadmap would fit on the clean rows of an injected suite, whose rolling
   windows still span their injected neighbours, so the reference would be shifted by the very
   faults it exists to reveal.
3. **The fusion is fitted on `val`, pooled across stations** (ADR-0030). A per-station fusion would
   be a different model wearing the same name.
4. **The threshold is chosen on `val`, on the ungated score, and `lambda` is tuned at that fixed
   operating point** (ADR-0032, ADR-0018 §1). The runner raises if the two disagree, which is the
   same assertion `bench_guard` makes at the same point. Re-thresholding after damping lets the
   detector undo the guard; `bench_guard` measured that outcome, and `lambda` comes out at zero.
5. **The calibrator that ships is the cross-fitted one** (ADR-0034), fitted on out-of-fold `val`
   scores. `bench_calibration`'s in-sample calibrator is the *control* that measures how optimistic
   that would have been. Shipping the control would mean serving probabilities wrong in precisely
   the direction that flatters a demo — which is why the test asserts the two calibrators disagree
   before asserting which one the bundle holds. Without that, the test would pass for either.

**Decision — the learned fusion is what ships.** ADR-0030 made it primary on measurement, and
ADR-0032 then refused the guard outright on the fixed-weight vector, every candidate `lambda` there
breaking the recall floor. The fixed weights remain a reported control and are not served.

**Decision — the version is an identifier, not a claim.** It is a short digest over the channel set,
the fit source, the seed, the selection suite, the variant and the station list. Two runs over the
same inputs produce the same version; changing any input changes it. Nothing is inferred from its
value, and it is deliberately not a metric.

**Decision — a bundle without `--scenarios` is legal and loudly useless.** It holds channels and
guards but no fusion, calibrator, threshold or `lambda`, and the runner logs a warning saying it
cannot fuse, calibrate, gate or flag. It exists so the channel layer can be exercised on its own;
the alternative — refusing to build one — would make the channel round-trip test carry the whole
supervised fit to assert something about pickling.

**How it is verified.** Four integration tests, each pinning one of the traps above by re-deriving
the expected object *from the benchmark modules themselves* and asserting exact equality — the
channel scores against `bench_channels`' own fit, the fusion's coefficients and intercept, the
threshold and `lambda` against `tune_lambda`'s choice, and the calibrator's whole transfer curve
against the cross-fitted one. Marked `slow`; they fit real channels over the real record.

**Verified at network scale, not only in tests.** A full nine-station bundle was built through
`make train`'s command line and loaded back: nine stations, five channels each, nine guards, a
fusion, a calibrator, a threshold and a `lambda`. The `lambda` it selected is the one ADR-0032
recorded for the shipping variant, arrived at independently here.

**One consequence to carry rather than discover.** The bundle is large — the LightGBM boosters
dominate it — and P9's gate is `docker compose up --build` on a clean clone with no network. Whether
the image ships a bundle or builds one is a real decision and is logged as a follow-up, not settled
here.

---

## ADR-0051 — the inference service: the serving order, a fourth scale, and a decomposition the contract can hold

**Date:** 2026-09-19

**Status:** Accepted. P7.2a — the detection half. Decision 3 was the human's choice among three
offered. The correction half is deliberately not in this ADR; see decision 4.

**Context.** `backend/app/services/inference.py` is the first place this engine is composed in the
**serving** direction. Every benchmark composes the same parts to *measure* them, and the difference
is not cosmetic: a benchmark scores a suite and reports aggregates, while the service answers one row
at a time into a frozen contract. Three questions had never had to be answered before, because
nothing had ever called these modules in this order.

### 1. The order, and the pairing that must not be broken

QC layer 0 → features → five channels → learned fusion → guard damping → **flag read off the damped
score at the bundle's ungated threshold** → calibration → root cause and attribution **on flagged
rows only** → narrative last.

The threshold pairing is the one to get right. The guard is a correction applied *at* an operating
point, not a different detector (ADR-0032), so the threshold must be the one chosen before damping.
A service that re-derived it after damping would ship a guard that does nothing while every log line
claimed it was on — `bench_guard` measured that outcome directly.

The root-cause gate is enforced rather than assumed, as ADR-0046 §4 requires in those words. The tree
answers "given a fault, what kind?", so it names a fault on a clean row too, on a large majority of
them. Ungated, it would decorate a calm network with confident diagnoses of faults that are not there.
Unflagged rows therefore carry **no root cause at all** — not `UNKNOWN`, which is an answer the tree
can genuinely give and would be indistinguishable from one it did.

Both diagnostic stages still *run* over the whole frame, because both read a row's neighbours: a
spike is defined by what surrounds it. The gate is applied to the answers, never to the input.

### 2. A fourth scale, derived by the sealed estimator and checked against the seal

§12.1's tree and §12.2's attribution both take `scales` as an input they divide by and never fit, and
both compare the standardised result against cut points they share. Shared cut points are meaningless
unless the scales are commensurable. Attribution needs a **vapour pressure** scale, and no frozen one
exists, because FaultLab does not inject into a derived variable. Attribution had no caller until now,
so nothing had ever had to answer where it comes from.

It is derived by `seasonal_persistence_scale` — ADR-0017's estimator, the one the sealed suites were
built with — applied to `e` on the same clean record. **Verified rather than assumed:** recomputing
the three measured variables' `sigma_r` by that estimator reproduces the sealed manifest exactly, so
the fourth is produced by a route already known to reproduce the other three.

The runner therefore recomputes all four and **refuses to build** if a measured one no longer matches
the seal (`SealMismatchError`). These are the parameters every injected magnitude in every sealed
suite was multiplied by; a bundle built against drifted ones would be calibrated to magnitudes that no
longer describe the suites it was measured on. `--reseal` cannot be the answer (ADR-0017).

### 3. Decomposing a learned fusion whose weights are not all positive

§11.3 publishes `w_i·s_i / Σ w_j·s_j`, which silently assumes non-negative weights. The fixed vector
supplies those; the shipping learned fusion does not. **Channel B's fitted coefficient is negative** —
a higher isolation score makes the model *less* confident of a fault. With mixed signs the denominator
can approach zero and individual shares can leave `[0, 1]`, which the frozen contract forbids: it pins
every share to `[0, 1]` summing to one.

Three options were put to the human. **Chosen: normalised magnitudes**, `|β_i·s_i| / Σ|β_j·s_j|`
(`fusion.learned_contributions`). It stays inside the frozen contract and it decomposes *the score
actually displayed*. The rejected alternatives: decomposing with the fixed weights would explain a
learned score with a vector ADR-0030 measured as mispriced, handing a judge two numbers that disagree;
amending the contract would break a Day-2 freeze five teammates build against.

**The cost is real and is paid explicitly.** A non-negative share cannot carry direction, so a
suppressing channel reads as support. The sign is not discarded: `fusion.opposing_channels` reports it
from the coefficients, the service carries it on every `Detection`, and §11.3's narrative is where it
is said out loud. The intercept is attributed to no channel — it is the row's baseline odds, not
anyone's evidence, and splitting it would be inventing some.

### 4. Why no `InferenceVerdict` yet

Correction needs fitted state this bundle does not have: Channel C's forecast, the multivariate
regression, inverse-MSE weights and the interval, all derived on `val`. Until it exists, emitting a
`Correction` with `applied=False` would dress a **missing feature** as a **considered refusal**, and
the frozen schema has no field that tells those apart. So this module returns its own `Detection` type
and the frozen verdict is assembled in P7.2b, when correction is real. Nothing incomplete is ever
serialised into the contract.

**How it is verified.** Seven integration tests over a genuinely fitted single-station bundle —
real channels, a real guard, a real fusion. Two earlier fixtures were wrong in ways worth recording,
and both are recorded in the test file rather than quietly fixed: a fusion fitted on identical
synthetic columns demanded all five channels fire at once, and a fusion fitted on six positives in
fourteen hundred rows had an intercept so dominant that its highest achievable score was a few per
cent, so a hardcoded threshold could never fire. The fixture now injects at a base rate in FaultLab's
region and **selects** its operating point with `select_threshold`, exactly as the runner does. A
fixture whose model is wrong in ways the real one is not tests only itself.

---

## ADR-0052 — the frozen verdict: four contract fields nobody had ever had to fill

**Date:** 2026-09-19

**Status:** Accepted. P7.2b — the correction half, and `InferenceVerdict` assembled for the first
time. Completes ADR-0051, whose decision 4 deferred exactly this. **Records a divergence from
§15.1's worked example** (decision 3), as CLAUDE.md requires.

**Context.** ADR-0051 built the detection half and deliberately stopped short of the frozen payload,
because correction needed fitted state the bundle did not carry. That state now travels in the
bundle, and `infer` assembles the contract. Filling it exposed four fields that the mock had
populated with plausible constants and that no ADR had ever defined. A frozen schema does not tell
you what its fields *mean*; it only stops you changing their shape.

### 1. The corrector's state travels in the bundle, derived by the benchmark's protocol

`train_bundle.fit_corrector` composes `bench_correction`, on ADR-0050's rule. Three things ship: the
§13.1 regression **per station per variable**, fitted on the clean record — ADR-0048 finding 3's
*fitted* regression, not the sign-blind predecessor that predicted humidity moving with temperature;
and the ensemble's inverse-MSE weights, residual interval and §13.2 gate thresholds, derived
**pooled across stations** because that is the level `bench_correction.derive` works at.

None of these is fitted by `correct` itself (ADR-0042 decision 3, ADR-0043 decision 7). The
derivation is a *protocol* — masked clean probes on `val` for the weights and interval, the fault
rows of the same suite for the gate — and a runner that re-derived it by a shorter route would ship
a corrector nobody benchmarked.

### 2. Sensor health has no oracle at serving time

`bench_correction` hands the gate **oracle health from the labels**, and says plainly that its gate
figures are an upper bound on that condition. Serving has no labels. So health is measured the way
§12.3 defines it — `health.assess` over the temporal residual, whether the row was flagged, and
whether the reading arrived — computed per variable over the window being served.

This is a real difference between the benchmarked configuration and the served one, and it is
recorded here rather than left for someone to discover: the corrector's gate will refuse more often
in service than the benchmark's gate did, because the benchmark's health was perfect by construction.

### 3. `detection_confidence` is not a second copy of the calibrated probability

§15.1's worked example shows `detection_confidence` and `calibrated_probability` carrying the same
value, and the Day-2 mock copied that. **Read as a rule it is a defect**: it would ship two names for
one number, which is precisely the conflation §11.1 exists to prevent and which
`schemas/inference.py`'s own docstring forbids the UI from performing.

So it answers a different question: **what fraction of the five channels actually spoke on this row.**
A row three channels were silent on is one this system is less sure about, whatever score the two
that spoke produced — and that fact appears nowhere else in the payload. It is exact, it needs no
fitting, and it is free to disagree with the probability, which a test asserts it does.

**The divergence from §15.1's example is deliberate and is this entry.** ROADMAP §15.1's *example*
and §11.1's *rule* conflict; the rule wins, because an example is an illustration and a rule is a
constraint.

### 4. `GuardVerdict` members are defined so each one is checkable

The enum's three members were introduced on Day 2 to close the contract and never given meanings
(their own docstring says §11.2 names no discrete outcomes). They now mean:

* `SENSOR_FAULT` — the row was flagged. §15.1's own example value.
* `GENUINE_EXTREME` — the guard **changed this row's outcome**: the fusion alone would have flagged
  it, and damping pulled it back under the same operating point. Measurable, not a judgement about
  how weather-like a row looks.
* `INDETERMINATE` — everything else, which is most rows. The guard adjudicates excursions; it has
  said nothing about a reading that was never in question.

The tempting alternative — every unflagged row is `GENUINE_EXTREME` — would be false for almost all
of them and would put the word "extreme" on a calm afternoon.

`reasons` names which of §11.2's four terms argue against weather, in a fixed order so two identical
rows cannot produce two different payloads. The cut that selects them is a **display** cut: it moves
no score, no flag and no metric, and is annotated as an input in the source.

### 5. Three smaller shapes, each chosen against a plausible wrong answer

* **Root cause on an unflagged row.** The contract requires the field, so ADR-0046 §4's gate cannot
  be expressed by omission. It is expressed by asserting nothing — `UNKNOWN`, no faulty variable,
  zero confidence. The classifier still never runs on those rows, so nothing is invented.
* **One correction per row.** §15.1 carries a single `correction`; where the gate auto-corrected more
  than one variable, the first in a fixed order wins — deterministically, rather than by whichever
  key a dictionary yielded first.
* **A row with nothing to decompose carries an empty `contributions` list**, not five equal bars.
  The schema permits empty; an even split would say "every channel contributed equally" where the
  truth is "there is no explanation to give".

### 6. The corrector answers for readings that are wrong, not for every reading that arrived

`bench_correction` masks the **labelled** cells and scores the corrector on those alone. It never
asks for an estimate of a reading that came through intact, and the serving path must match or it is
a different system. The first wiring did not: run against a real station's clean record it proposed
a replacement for **1976 of 2000 rows**, on a station with two flagged rows. Every one would have
reached §13.3's audit trail as a correction of a reading that needed none, and the dashboard would
have shown a healthy station disagreeing with itself almost everywhere.

A cell is now eligible three ways, each the serving analogue of something a FaultLab label carries:
the reading is **absent** (the hole §13 exists to fill); **Layer-0 flagged it**, which is a statement
about that variable specifically; or the **detector flagged the row and §12.2 blamed that variable** —
a label's `variable` field is what the benchmark masks by, and attribution is what supplies it when
there is no label. After the fix the same window proposes one correction.

Two tests hold it: no healthy row is offered a replacement, and a genuinely missing reading still
is. The second exists because the first alone would be satisfied by a corrector that never proposes
anything, which is a different bug wearing the same green tick.

### 7. Two defects this phase found by running the real thing, not the tests

Both were invisible to a green suite, and both are recorded because the *way* they hid is the
lesson.

**A single impossible reading stopped the whole network fit.** `scales_for` derives the vapour
pressure scale through `physics.vapour_pressure`, which refuses a relative humidity of exactly zero —
correctly, since §10.1 says it does not occur at the surface and classes it as suspect. Two of the
nine vendored stations carry exactly one such reading. Every test passed throughout, because both
test stations are among the seven that do not. It surfaced only on `make train` at network scale.
The reading is now skipped exactly as a null is, using §10.1's own bounds rather than a restated
range; clamping or substituting would invent a reading, and `sigma_r` is what every injected
magnitude in every sealed suite was multiplied by.

**The correction-scope defect above was equally invisible**, because a correction on a clean row is
a well-formed payload that validates, serves and looks entirely reasonable one row at a time. It is
only wrong in aggregate.

**The standing consequence:** the two-station integration tests do not substitute for running
`make train` and serving a real window afterwards. Both are now part of finishing a change to the
runner or the service, not an optional extra.

**How it is verified.** Fifteen integration tests over a genuinely fitted bundle, plus a
nine-station bundle built through `make train` and served against a real station's window.
Construction is
itself an assertion — the contract validates contributions summing to one, severity agreeing with
its own score's band, and a timezone-aware timestamp — so a run that produces a verdict per row has
already proved all three. Two are asserted directly because nothing else would catch them: that the
raw observation is unchanged on the row the corrector disagreed with most (ADR-0005), and that
`detection_confidence` and the probability actually differ somewhere.

---

## ADR-0053 — persistence: history is append-only, and the human override is a row

**Date:** 2026-09-20

**Status:** Accepted. P7.3 — the migration for verdicts, alerts, sensor-health series and feedback,
and §13.3's audit trail. **Amends ADR-0005**, whose append-only guarantee covered `observations`
alone, and **changes a table declared at P0** by dropping `corrections.human_decision`.

**Context.** ADR-0052 closed the engine's serving path: `infer` produces the frozen
`InferenceVerdict` end to end. Nothing had anywhere to put it. `db/models.py` held the P0 spine —
station, observation, correction — and said in its own docstring that verdicts, alerts and health
series would "arrive with the phases that produce them, added by migration rather than declared
speculatively now." This is that migration.

Reading §13.3 closely before building it turned what looked like four `CREATE TABLE` statements into
three decisions about what history *is*.

### 1. Append-only covers history in general, not `observations` in particular

ADR-0005 made the raw reading immutable and proved it with database triggers rather than ORM
manners, on the argument that a rule living only in application code protects only the callers who
go through that code. §13.3's second sentence extends the same demand past the raw row:

> Raw is **never** mutated. A human override writes a `feedback` row; **it does not edit history
> either.**

"Either" is doing the work. An alert whose `acknowledged` flag is UPDATEd in place has had its
history edited exactly as surely as a mutated reading would — the difference is only that nobody
thinks of a boolean as history. So migration `0002` attaches UPDATE and DELETE triggers to **all
five** tables that record what happened: `corrections`, `inference_verdicts`, `alerts`,
`sensor_health` and `feedback`. The list is a module constant in the migration precisely so that
adding a table without adding it there is visible rather than silent.

The per-table justifications differ and are worth separating, because "immutable by policy" invites
an exception the day something is inconvenient:

- **`corrections`** is the record of what we *proposed*, not of what we now think. Revising a
  proposal in place destroys the only evidence that we ever proposed something else.
- **`inference_verdicts`** is what the model said. A re-judgement under a new bundle is a new fact
  about a new model, and overwriting would erase that the answer changed at all.
- **`sensor_health`** has a reason peculiar to itself: the drift slope and its confidence interval
  are fitted *across* the series, so editing yesterday's point silently rewrites today's degradation
  outlook. The number that moved is not the number you edited.
- **`feedback`** is the training signal §13.5's loop runs on. "The operator changed their mind at
  14:10" is a different datum from "the operator said GENUINE" — and it is the one that tells you
  the guard was confusing. An UPDATE throws exactly that away.

### 2. `corrections.human_decision` is dropped, and the contract does not change

P0 gave `corrections` a nullable `human_decision` column — "accepted | rejected | flagged_genuine,
or NULL while awaiting review". It was declared before `feedback` existed and it cannot survive
beside it: a column that is NULL until a human reviews can only ever be filled by an UPDATE, which
is the operation §13.3 forbids. Leaving it would have been publishing a loaded gun beside a sign
asking people not to fire it.

`alerts` is therefore created **without** `acknowledged` and **without** `human_decision`, although
`AlertSummary` in the frozen contract carries both. They are **derived from the latest `feedback`
row** rather than stored. This is the whole point of the arrangement: the current state is a
question you ask of the history, not a second copy of it that must be kept in step.

**The frozen contract is untouched, and that was checked rather than assumed** — `make
contract-verify` reports `openapi.json` matches the live application. The API still answers with
both fields; only their storage changed. A schema freeze constrains what we publish, not how we
write it down.

### 3. §13.3 names two fields `0001` had nowhere to put

> Every correction row stores: `observation_id, raw_value, corrected_value, method, confidence,
> prediction_interval, reason_text, model_version, created_at`.

`raw_value` and `reason_text` were missing. Both are added.

`raw_value` is **nullable**, and the reason matters: a MISSING reading is corrected from absence,
so there is nothing to record, and a zero would be a fabrication in the one column an auditor reads
to find out what we replaced. It is copied onto the correction row although the observation is one
join away, because §13.3 asks for it *on the correction row* — an auditor reading the trail should
see what we replaced beside what we replaced it with, without being asked to trust a join they
cannot see.

`reason_text` is NOT NULL. It is added with a `server_default` that exists for the length of the
migration and is then removed: a NOT NULL column cannot be added to a table that might hold rows
without one, and leaving the default in place afterwards would let a future insert omit the reason
and receive an empty string instead of an error.

### 4. The verdict is stored twice, and something checks that the two agree

`inference_verdicts` holds the whole frozen payload as JSON **and** a dozen scalar columns beside it.
The payload is the record — it round-trips back into an `InferenceVerdict` that compares equal to
the one served. The columns are an index, so that "every CRITICAL alert at this station last week"
is a query rather than a scan that deserialises thirty thousand documents.

Two representations of one fact drift unless something checks, so a test reconstructs the verdict
from the payload and asserts the indexed columns match what it holds. The alternative designs were
both worse: fully normalised, and the verdict you reconstruct is not provably the verdict you
served; payload only, and the alert list becomes the slowest screen in the product.

**Uniqueness is on `(observation_id, model_version)`, not `observation_id`.** Replaying a window
through the same bundle must not double the record — P7.6's stream simulator will lean on that. A
*new* bundle re-judging an old reading is a genuine new fact and gets a new row.

### 5. The export speaks §13.3's vocabulary, not the schema's

The column is `proposed_value`, because from the writer's side that is what it is: a proposal, never
applied. §13.3 calls the field `corrected_value`, because from the auditor's side that is what it
is. The export uses §13.3's name, and the test that guards it reads its expected field list **out of
the roadmap** rather than out of the module — otherwise it would only be proving that the code
agrees with itself.

`prediction_interval` is **one** CSV column holding `[30.9, 32.5]`, not two. Splitting it into
`pi_lower` and `pi_upper` would read better in a spreadsheet and would quietly drop a field §13.3
names from the export.

### 6. The migration duplicates the trigger helper rather than importing it

`0002`'s `_create_append_only_triggers` is a near-copy of `0001`'s, parameterised by table. A
migration is a historical record: one that imports a helper from application code — or from a
sibling revision — starts failing the day that code is refactored, and a migration that cannot be
replayed from empty is not a migration. The cost is a few repeated lines; the alternative is a
history that rots.

The same reasoning fixes the closed sets as SQL literals in both the migration and `records.py`
rather than importing `Severity`, `GuardVerdict`, `Variable`, `DegradationRisk` and `HumanDecision`:
a CHECK constraint has to be a literal in the migration that creates it, and the database must
reject a bad row even when the writer never imported our enums.

### 7. `backend/app/db` joins mypy's `files`

On ADR-0017's precedent for `eval` and ADR-0049's for `services`: a package is type-checked from its
first commit or it is retrofitted later, and retrofitting is what needed an ADR last time. The
package was already clean, so it cost nothing now. It is also where the request path meets persisted
state, and a wrong type there is written down rather than merely returned.

### A defect this found, and it was a test passing for the wrong reason

`test_schema_governance.py::test_a_correction_cannot_reference_an_observation_that_does_not_exist`
inserts an orphan correction and asserts the database refuses it. After the migration made
`reason_text` NOT NULL, that test **kept passing** — on the NOT NULL violation, never reaching the
foreign key it exists to check. One sibling test failed loudly and led here; this one would have sat
green indefinitely, guarding nothing.

It is the same shape as the two defects ADR-0052 recorded: the suite stayed green while the thing
under test stopped being tested. Both of that pair were found by running the real system rather than
the tests. This one was found by reading why a *neighbouring* test failed — which is the argument for
treating a single failure in a shared fixture as a question about every test using it, not just the
one that went red.

The fix is to supply the columns, not to relax them: `INSERT_CORRECTION` now names `raw_value` and
`reason_text`, and the orphan test reaches its foreign key again.

### What is deliberately not here

**No repository for verdicts, alerts or health.** P7.3 is the migration plus §13.3's trail; the
read and write paths for those tables belong to P7.4, where `fixtures.py` is replaced and there is a
caller to shape them around. Writing them now would be guessing at handler signatures that the
frozen contract already fixes.

**Nothing writes these tables yet.** `infer` still returns a verdict rather than persisting one.
That wiring is P7.4's, and it is named there rather than being smuggled in here.

**How it is verified.** Twenty-seven integration tests against a really-migrated SQLite database,
every one of them writing raw SQL rather than going through the ORM — which is the only way to test
a guarantee that must hold for a maintenance script, a `psql` session, or next year's teammate. They
cover: the four tables created and the spine surviving; a one-revision downgrade leaving the spine
intact; UPDATE refused on all five history tables and DELETE on the verdict; a human override
recorded while the alert it comments on stays exactly as raised; an operator changing their mind and
both rows surviving; the closed feedback set; the replay and re-judgement rules; the payload
round-tripping to an equal `InferenceVerdict`; the indexed columns agreeing with it; and the export
carrying every field §13.3 names, in both formats, including when there is nothing to export.

---

## ADR-0054 — the database in the request path, and two routes that stopped lying

**Date:** 2026-09-20

**Status:** Accepted. P7.4a — the first third of P7.4. **Moves the frozen contract**
(decision 5), which §15.1 requires be said out loud, and **retires the Day-2 determinism
property for one route** (decision 4).

**Context.** P7.3 built the tables; nothing reached them. Every handler still served
`api/v1/fixtures.py`, and `main.py` had no lifespan, no engine and no bundle — so there was no
way for a handler to read anything real. P7.4 is "the real endpoints", and it is too large for
one unit: it needs state in the process, a write path, nine handler bodies, and it invalidates
the premise the API test suite is built on. It is therefore split the way P7.2 was split when
the corrector turned out to need fitted state of its own.

- **P7.4a** (this): the database in the request path — a lifespan, a session dependency, station
  seeding, and the two system routes answering real state.
- **P7.4b**: ingest — persist the raw row, load the trailing window, `infer`, persist the verdict
  and raise the alert.
- **P7.4c**: the read endpoints, retiring the rest of `fixtures.py`.

These two routes go first because everything else needs what they need, and because they were the
two that had already gone wrong.

### 1. A stale status string is worse than a missing one

Readiness reported `model_registry: not ready`, detail **"no trained model until P3"**. That was
accurate the day it was written. By P7.1b a bundle existed; by P7.2b the engine was serving
verdicts end to end; P3 was four phases past. STATE.md carried it as follow-up 18 for exactly this
reason — the *status* was stale, and the danger was that someone would read the *string* and
believe it.

This is the failure mode worth naming, because it is not a bug in any ordinary sense: nothing
raised, no test went red, and the route returned a well-formed payload the whole time. A hardcoded
status does not rot loudly. It keeps rendering, and it is believed precisely because it looks like
a measurement. The fix is not a better string; it is deriving the answer from the thing it
describes, so that the only way it can be wrong now is for the system to be wrong.

### 2. Neither a missing bundle nor a dead database stops the process starting

`load_bundle_or_reason` catches every failure and turns it into a sentence; the lifespan records
it and serves anyway. This is deliberate, and it is the more useful failure. A process that
refuses to start tells an operator nothing except that it is gone. A process that starts and
reports `model_registry: not ready — no bundle at models/current; run make train` can be asked
what is wrong over HTTP.

It is also the state the system is genuinely in on a fresh clone, which is the state P9's gate
tests (ADR-0050: a clean clone with no network).

The stale-bundle refusal ADR-0049 introduced survives this unchanged: `StaleBundleError` becomes a
not-ready answer naming the skew, never a warning nobody reads. A pickle read under a different
scikit-learn can reconstruct a *different detector* that still scores and still passes every bounds
check, so it must not be served.

### 3. Readiness asks the database something real

The check counts stations rather than issuing `SELECT 1`. `SELECT 1` proves only that a connection
opened — which is true of an empty SQLite file and true of a PostgreSQL server whose migration
never ran. A service that reported ready in that state would then 500 on every request that touched
a table. Naming a table the schema defines makes the check fail exactly when the schema is absent,
which is the operational case that matters: the container came up, the database is *there*, and
`alembic upgrade head` did not run.

An empty-but-migrated registry is reported as ready with `0 station(s) registered`. The service can
serve; it simply has nothing to show until `make seed` runs. Conflating "no data" with "broken"
would make the probe fire during a normal first boot.

### 4. One route leaves the determinism property, and the property stays

`test_mock_server.py` asserts every GET is byte-identical across calls, on the argument that a mock
whose answers move produces frontend bugs that do not exist. That argument is exactly right *for a
mock*. `/api/v1/health` is no longer one: it reports dependency state at a real instant, so
`checked_at` moves by design, and a readiness probe that answered identically whether or not the
database was up would be worse than useless.

So the route is removed from that test's path list, with the reason written at the removal, and
**the assertion itself is untouched** — it still binds every route that has not yet been made real,
which is the whole point of removing one entry rather than loosening the check. §1.1 forbids
weakening a test to make a suite pass; this is the other thing, a premise that genuinely expired for
one route and still holds for the rest.

`/models/status` **stays** in the list. It reports the loaded bundle, and a bundle does not change
while the process runs, so it is still byte-identical — a useful reminder that "real" and
"nondeterministic" are not the same property.

### 5. The frozen contract moved, and it moved by three lines of description

`make contract-verify` failed, and §15.1's rule is to say so out loud rather than regenerate
quietly. What changed: the `description` of `GET /api/v1/health`, and the addition of a
`description` for `GET /api/v1/models/status`, which previously had none. **No route, no method, no
field, no type and no status code changed** — the diff is three lines, all prose.

It had to move. FastAPI publishes a handler's docstring as the operation description, and the old
one said *"The mock reports the honest state of a Day-2 system: the process is up, and nothing is
wired to it yet."* Keeping the contract byte-stable would have meant keeping that sentence in the
published document after it became false — the same failure as decision 1, committed on purpose to
avoid a regeneration. Generated clients are unaffected: a description is not a type.

### 6. `app` must not import from `scripts`

The seeding rows come from `scripts/data_acquisition.STATIONS`, where each station's coordinates
were discovered and confirmed against Meteostat's own metadata — the same list the parquet files in
`data/raw/` were fetched against. Restating them in `app` would create a second copy of a latitude
with no way to tell which copy the data belongs to.

The first attempt therefore had `app/db/repositories/stations.py` import `data_acquisition`, and
**mypy caught it**: `scripts` is on pytest's `pythonpath` and is not part of the application
package. That is not a typing inconvenience, it is a container failure in waiting — the module
would import in every test and fail at start-up wherever `scripts/` was not on `sys.path`.

So the dependency runs the other way. The repository declares what it needs as a **`Protocol`** —
the seven attributes of a station spec — and takes the rows as an argument;
`scripts/seed_stations.py` supplies `STATIONS`. The application package knows *how* to write a
station and the script knows *which*, neither imports the other, and the single source of the
coordinates is unchanged.

### 7. `create_app` is a factory, and the module-level `app` remains

Handlers now hold state, and state constructed at import time can only be replaced by
monkey-patching. `create_app(database_url=..., model_dir=...)` builds an application bound to one
database and one bundle; `app = create_app()` keeps `uvicorn main:app`, the contract export and
every existing importer working unchanged.

The readiness tests build several applications in one process and run each through its **real
lifespan** — `httpx.ASGITransport` does not fire lifespan events, so entering `lifespan_context`
by hand is what makes them a test of the wiring rather than of a half-constructed app. It also
avoids adding `asgi-lifespan` for one line of behaviour, which §1.1 would have required a
justification for.

**`model_dir=None` means "fall back to settings", not "no bundle".** The tests spell "no bundle" as
a directory that does not exist, which is both unambiguous and the real fresh-clone case. The
distinction is not pedantic: a test that fell back to settings would load the developer's own 57 MB
`models/current`, so `/models/status` would report a temporal model on a machine where `make train`
had been run and none on a machine where it had not. A suite whose answers depend on who runs it is
not a suite.

### 8. `/models/status` serves no metric at all, and says why

§15.1 asks for a "metric snapshot". This route serves versions and an **empty** `metrics` list.

§14.6 allows a metric onto a surface only as a programmatic copy from a named
`benchmarks/results/*.json`, and the schema makes `source` required for exactly that reason. But
*which* run is the published one is a decision nobody has made — the directory holds several per
benchmark. Emitting a plausible number here would route straight around the provenance gate that
the rest of the project is gated by. Leaving the list empty is the honest state, and the gap is
recorded in STATE.md rather than papered over.

**How it is verified.** Fifteen tests. Station seeding inserts the whole vendored network, takes its
coordinates from the acquisition spec, and is idempotent on a second run. Readiness distinguishes
migrated from unmigrated, names the loaded bundle, is the conjunction of its dependencies, and is
stamped at a real aware-UTC instant. Liveness still answers 200 on the same request cycle where
readiness says no — the distinction §15.1 insists on, asserted rather than assumed. `/models/status`
reports the real bundle version, one entry per fitted station, the temporal model only when one is
loaded, and nothing at all when no bundle is. Beyond the suite, `alembic upgrade head` and
`make seed` were run against an empty scratch database: both migrations applied from nothing, then
nine stations landed and a second run inserted none.

## ADR-0055 — ingest: a row is not a frame, and the interesting answer is "no"

**Date:** 2026-09-21

**Status:** Accepted. P7.4b — the second third of P7.4. **Moves the frozen contract by one
`description` field** (decision 7), which §15.1 requires be said out loud, and **pins the handler's
function name** so that `operationId` did *not* move with it.

**Context.** P7.3 built `inference_verdicts`, `alerts` and the audit trail and left them empty —
there was no caller. P7.4a put a session and a loaded bundle in the request path and made two
system routes answer from reality, but nothing yet *wrote*. `POST /observations` is the first
handler that writes, and the first that has to reconcile two shapes which do not match.

§15.1 defines ingest as "single or batch": one reading at a time is the normal case for a live
stream. `services.inference.infer` scores a **frame** — every channel normalises against fitted
per-station state, the rolling library reaches 168 hours back, every lag is defined by position,
and `build_features` refuses a gapped grid outright. A single row carries none of that.

So ingest stores the reading, rebuilds the window around it from the record it already has, scores
the window, and keeps the answer for the row that arrived. Almost all of the difficulty is in the
cases where it must decline to answer.

### 1. The context requirement is read off the feature library, never written down

`CONTEXT_HOURS = max(max(ROLLING_WINDOWS_HOURS), max(LAG_HOURS))`. It is 168 today because §10.3's
deepest rolling window is 168 and the lags reach 24.

It is composed rather than stated because of how this would fail otherwise. If someone adds a
336-hour window and this stays at 168, nothing breaks loudly: the window ingest loads is simply too
short, the affected feature columns come back null, every channel still scores, and every verdict
near the edge of the record is computed from a quietly smaller feature set. The number would still
look ordinary. Deriving it means the only way to get it wrong is to change the library and the
constant follows.

### 2. The decision this module exists to make is when *not* to answer

`inference._verdict` maps a null score to `0.0`, and `severity_for_score(0.0)` is `NORMAL`. An
unscorable row pushed through `infer` therefore returns a well-formed payload asserting the reading
is fine — **indistinguishable from a row the detector examined and cleared**, and nothing raises.

This is the same failure ADR-0054 removed from the readiness route, arrived at from the opposite
direction: there, a hardcoded string kept rendering after it became false; here, a real code path
would manufacture a confident verdict out of insufficient input. Both produce a well-formed answer
that nothing contradicts, and both are believed because they look like measurements.

The consequence is structural: **the check cannot live inside `infer`, because by then the null has
already become a number.** It happens before the call, in `_score_station`, and the tests pin it
there.

**There are two ways to arrive at that verdict, and the first cut of this module only closed one.**
Guarding *where the record starts* is not the same as guarding *whether it contains anything*. A
station that reported once sixty days ago and then went quiet passes an `earliest_observation`
check by sixty days, `on_regular_hourly_grid` fills the context window with null rows, every
channel still scores, and the fused score comes back near zero.

This was not reasoned about — it was measured, by posting exactly that reading at a database
holding three reported hours in a 169-hour window. The answer was
`202 accepted=1 rejected=[] severity=NORMAL score=0.0013 calibrated_probability=0.0`: a confident
clean bill of health computed from 1.8% of a window, with nothing in the response to distinguish it
from a reading the detector examined. **The suite was green at the time**, because every history
test stored a contiguous record and only ever varied how far back it reached.

**The floor that closes it is the feature library's own, not a number chosen here.** §10.3 already
declares `MINIMUM_WINDOW_COVERAGE = 0.75` — "high enough that the statistic still describes the
window it is named after, low enough that an ordinary instrument outage does not blank a whole week
of features" — and `minimum_samples(window)` applies it. Ingest requires that same coverage of the
window it reconstructs. This is decision 1's rule a second time: the requirement is *read off* the
library, so it moves when §10.3 moves, and the alternative would have been to invent a percentage
here and have two coverage rules that can disagree.

**Row presence is counted, never per-variable nullness.** A reported hour whose temperature is
absent is signal — it is what MISSING and COMMUNICATION detection are *for*, and
`_float_or_none` preserves it deliberately. Folding it into a coverage count would make ingest
refuse precisely the faults the system exists to find.

### 3. "Refused" means stored but not scored, and the reason says so

`IngestResponse` has exactly two places to put a row — `verdicts` and `rejected`. There is no third
state for "kept but not scored", and inventing one would move the freeze on a route P8 has not yet
built a client against.

So a row that cannot be scored is reported in `rejected`, **and its raw reading is still stored**: a
reading we cannot score is still data, and ADR-0005 makes `observations` the append-only record of
what arrived, not of what we managed to understand. Because the field name alone would suggest the
row was discarded, every reason string for this class begins with the words "stored, but not
scored". A client that shows the user `rejected` verbatim then tells the truth without knowing any
of this.

Four refusals, and what each one refuses to guess:

| Refusal | What guessing would have cost |
|---|---|
| Too little history | A `NORMAL` verdict this system has not earned (decision 2) |
| Station absent from the bundle | Scoring against another station's fitted reference — §10.5 fits per station, so the numbers would look ordinary and mean nothing |
| Duplicate `(station, instant)` | An UPDATE. §13.3 and ADR-0005 forbid it: a re-sent reading is a second claim about one moment, and which is right is not knowable here (TM-16) |
| Unknown station | A station row conjured from a typo in a payload, after which every network-level view quietly includes it |
| Window too sparse | The same `NORMAL` verdict, reached from the other side: the record reaches back far enough but is mostly absent (decision 2) |

The history refusal reports how much record it *did* find, so the answer is actionable rather than
merely negative.

### 4. An alert is raised by the operating point, not by the severity band

The rule is `score >= bundle.threshold` — exactly the rule ADR-0051 wired into serving: the flag is
read off the damped score at the bundle's ungated operating point.

Alerting off the severity band instead would have been the easier read and would have raised alerts
for rows the detector did not flag. Every false-alarm number in `benchmarks/results/` describes the
operating point; an alert stream driven by anything else is not the system that was measured.
Severity remains a presentation layer (§11.1).

### 5. No bundle is a 503, not an empty 202

A client cannot distinguish "nothing was wrong with your rows" from "this service has no model" by
looking at an empty list. Readiness already reports the second state, and an ingest route that
returned 202 there would contradict it. `NoModelLoadedError` becomes a 503 naming the remedy.

### 6. The column names change at the repository boundary, once

The schema says `observed_at`, `temperature_c`, `pressure_hpa`, `relative_humidity_pct` — explicit
about units, because §6.5 is explicit that a schema vague about units is how a pressure residual
becomes meaningless. The engine says `time`, `temperature`, `pressure`, `humidity`, because that is
what every channel, feature and benchmark was written against.

Renaming once, here, is cheaper than either side moving: the alternatives are a migration touching
every table or a rewrite touching every benchmark, both churn in service of a naming preference.
The window query builds the full `ENGINE_COLUMNS` frame **even when it has no rows**, because an
empty frame with the wrong columns fails later and further from the cause than one with no rows.

`as_utc` in `db/repositories/__init__.py` carries a deliberate asymmetry with
`session._adapt_datetime`, which *refuses* to guess a timezone for a caller's naive datetime. At the
boundary where a human or an external feed supplies a timestamp, missing information must be refused
(§6.5). On the way back out of our own database, the timezone is a fact the schema already fixed —
SQLite defines `CURRENT_TIMESTAMP` as UTC — so labelling it is not a guess.

### 7. The contract moved by one `description`, and the handler kept its name so that it was only that

FastAPI publishes handler docstrings as `description` **and derives `operationId` from the handler's
function name.** The first cut of this work renamed the handler `ingest` → `ingest_observations`,
because the module now imports a service function also called `ingest` and the two collided at
module scope. `make contract-verify` caught what that cost: `operationId` moved from
`ingest_api_v1_observations_post` to `ingest_observations_api_v1_observations_post`.

**That is not a prose change.** `operationId` is the method name every generated client gets, and
P8 generates its frontend client from this document. Renaming a handler for local tidiness would
have renamed a method in somebody else's code.

ADR-0054's precedent is that the contract moves when keeping it byte-stable would mean publishing a
false sentence — it moved three lines of prose because readiness said "nothing is wired to it yet"
and that had become untrue. The test is whether there is an honest alternative. Here there was:
importing the service as `ingest_rows` costs one line and no falsehood. So the handler keeps the
plain name, `operationId` is byte-identical, and **the reason is recorded at the import** rather
than only here, because the next person to read that alias will otherwise tidy it away and move the
contract silently.

What did move is the docstring, which had become false in the same way readiness had: it said the
verdicts were "provisional until the engine exists", and the engine exists. One line of
`contracts/openapi.json` changed; no route, method, field, type, status code or `operationId`.
Regenerated and recorded, as §15.1 requires.

### 8. Three exceptions were renamed to the codebase's convention

`DuplicateObservation`, `UnknownStation` and `NoModelLoaded` gained the `Error` suffix that
`StaleBundleError` already had, on ruff's N818 rather than on taste. Noted only because the names
appear in this ADR's earlier drafts and in no released interface.

### 9. One mock test was retired, because P7.4b removed the thing it described

`test_mock_server.py::test_ingest_returns_one_verdict_per_observation` asserted the Day-2
behaviour — one echoed fixture verdict per submitted row, for `AWS-042` and `AWS-011`, stations the
mock invented and the vendored network does not contain. With a real handler and no bundle loaded,
that route now answers **503**, and the test failed exactly as it should have.

It is **removed rather than adapted**, with the reason written at the removal, which is the
treatment `/api/v1/health` got in ADR-0054 when it left the determinism list. Adapting it would
have produced a test that asserts real behaviour while sitting in a file whose stated subject is
the mock's determinism, and the replacement — a verdict checked against something that actually
produced it — needs a migrated database and a fitted bundle, which is `test_ingest.py`.

What stays in that file are the two ingest refusals (naive timestamp, empty batch). They were never
mock behaviour: FastAPI validates the body before the handler runs, so they bound the real route all
along. In their place is one test pinning what this bundle-less app must say when asked to score —
503, not an empty 202 — because `/api/v1/models/status` on the same app already admits no model is
loaded and the two must not disagree.

**This is the P7.4 pattern, and P7.4c will hit it nine more times.** `fixtures.py` is replaced, not
extended; each route that becomes real retires the mock assertions describing it, and the retirement
is recorded where the test used to be rather than in a commit nobody re-reads.

**How it is verified.** Eighteen tests in `backend/tests/integration/api/test_ingest.py`, against a
migrated and seeded SQLite database and a genuinely fitted bundle — fitted rather than stubbed,
because a bundle that could not really score would let the wiring pass while producing nothing, and
with its operating point *selected* on the fitted scores rather than assumed, since this fusion's
intercept at a realistic base rate makes a round number like 0.5 flag nothing and turn every alert
assertion into a measurement of a constant.

A reading comes back with a verdict; the raw row is persisted exactly as sent; the verdict
round-trips out of its JSON payload to an equal object; a batch returns in submission order. A
reading with no history is **not** reported as `NORMAL` and a reading with too little history is
still stored — the two tests decision 2 exists for. **A sparse window is refused even though the
record reaches back**, which is the defect above, pinned with the measured payload quoted in the
test. The context requirement is asserted against the feature library's own longest reach rather
than against 168, and the sparsity floor against `minimum_samples` rather than against 127 — both
sides of it, since a floor tested only from below is indistinguishable from "the window must be
complete", which would refuse most real stations and one of the nine vendored ones. An alert is raised for a flagged
reading and points at its verdict; a clean reading raises none. A re-sent reading is rejected rather
than applied twice; an unknown station is refused with its name; a station the bundle cannot score
is refused rather than guessed; ingest refuses outright with no bundle loaded; a naive timestamp is
refused at the boundary.

## ADR-0056 — the alert stream reads from the record, and two fields that are not columns

**Date:** 2026-09-21

**Status:** Accepted. P7.4c, first half — the alert routes. **Moves the frozen contract by two
`description` fields** (decision 5), which §15.1 requires be said out loud. **Takes `POST
/alerts/{id}/feedback`'s persistence from P7.5** (decision 4), which STATE.md's P7.3 note
explicitly permits.

**Context.** P7.4b gave ingest somewhere to write: a flagged reading becomes a verdict row and an
alert row. Nothing read them back. `/alerts`, `/alerts/{id}` and `/alerts/{id}/feedback` still
served `fixtures.ALERTS` — three invented alerts at `AWS-042` and `AWS-063`, stations the mock
invented and the vendored network (`AWS-001`…`AWS-009`) does not contain.

P7.4c is "the read endpoints", and it is larger than one unit: seven handlers across four
different sources. This ADR covers the alert half, which is the half whose data already exists.
The station half is blocked on something P7.4c discovered, recorded in decision 7.

### 1. `acknowledged` and `human_decision` are derived on every read, never stored

ADR-0053 §2 fixed this and P7.4c is where it becomes real. They are not columns on `alerts` and
cannot become columns without reintroducing the UPDATE §13.3 forbids: acknowledging an alert would
rewrite the row that records it was raised. So `alerts` stays a record of what happened, `feedback`
stays a record of what a human said about it, and the API joins them on the way out.

**The reason this lives in a repository rather than in three lines of handler.** Both fields have
defaults on `AlertSummary` — `False` and `None`. A handler that forgets the join returns a
well-formed alert saying nobody has looked at this one. Nothing raises, no test that only checks
shape goes red, and an operator is shown an untouched alert they personally dismissed. One join in
one place is what stops that being re-decided per route.

`acknowledged` is derived from the decision rather than stored beside it — it is exactly "the left
join found a row" — so the two cannot disagree.

### 2. The tiebreaker is not belt-and-braces, and it was measured

The latest feedback row is selected `ORDER BY created_at DESC, id DESC`. The second term matters:
**SQLite's `CURRENT_TIMESTAMP` has one-second resolution.** Two decisions recorded on one alert
inside the same second carry an identical timestamp — checked directly, both rows came back stamped
`2026-09-20 21:22:32` — so ordering by the timestamp alone is a tie, and a tie is broken by whatever
the query planner returns first. For two *opposing* verdicts, `confirmed` and `false_alarm`, that is
a coin flip on what the operator sees.

**The tests covering this passed before the fix**, because SQLite happened to return the higher id.
That is the whole problem with the case: it is not reproducible by running it. It was established by
mutating the production query to `id ASC` and confirming both tests went red, then restoring
`id DESC`. A test that cannot be made to fail is not evidence, and these two now are.

### 3. The detail route serves the stored verdict, and does not recompute it

`/alerts/{id}` reads `inference_verdicts.payload` back and validates it. Re-scoring the reading with
today's bundle would answer a different question and could contradict the alert shown beside it on
the same page. §13.3 asks for the record of what was decided, which is what was written down when it
was decided.

`payload` is read defensively for one non-obvious reason: the two supported backends return it
differently. SQLite stores the JSON as text and hands back the string `store_verdict` wrote;
PostgreSQL's `JSONB` comes back already parsed by the driver. One code path validates whichever
arrived, rather than one that happens to work wherever it was last run.

### 4. Feedback persists here, and P7.5 keeps its alerting half

STATE.md's P7.3 note says the derivation "lands with P7.4c or P7.5". The write is taken now because
the derivation ships in *this* unit, and a derivation whose only input can be produced by
hand-inserting a row is half-tested. The route's own test posts feedback over HTTP and then asks the
list route what the alert says — which is the only way to tell a persisted decision from an
acknowledged one.

That distinction is the point. The mock returned a well-formed `AlertFeedbackAck` and stored
nothing, and no test of the ack could have noticed: this is the same shape as the readiness string
(ADR-0054) and the unscorable-row verdict (ADR-0055 §2). The reply looked like the thing it was
describing.

It appends and never updates. An operator who changes their mind writes a second row; the first
stays as evidence of what was believed when, which is also why the reader takes the latest rather
than a flag.

### 5. Two `description` fields moved; no `operationId` did

`/alerts/{id}` gained a description (the handler had no docstring), and `/alerts/{id}/feedback`'s
changed because it said "the mock does not persist — it acknowledges", which is now false. No route,
method, field, type, status code or `operationId` moved: ADR-0055 §7's rule held, and the handler
names were left alone deliberately. Regenerated and recorded, as §15.1 requires.

### 6. Three mock tests were retired, and two paths left the determinism list

`test_alert_detail_carries_a_verdict_that_validates`,
`test_alert_detail_verdict_is_rebased_onto_its_own_station` and
`test_alert_filters_narrow_the_result` asserted the Day-2 mock: the canonical verdict rebased onto
`AWS-042` and `AWS-063`, and three invented alerts filtering to one. Removed rather than adapted,
with the reason written where they were — the treatment `/api/v1/health` got in ADR-0054 and the
ingest echo got in ADR-0055 §9. Everything they covered is asserted in `test_alerts.py` against rows
the test wrote itself.

`/api/v1/alerts` and `/api/v1/alerts/ALERT-0001` left the byte-identical-across-calls list. They are
no longer mocks; what they return depends on what has been ingested. Asserting that an empty
database answers identically twice would be asserting nothing.

### 7. What P7.4c found and could not fix: `/stations/{id}/health` has no source

Recorded here rather than discovered again later. **Nothing writes `sensor_health`.** P7.3 created
the table; ingest writes verdicts and alerts and not health. `services.inference._health_for`
*computes* §12.3's health per variable — and then discards everything except the number, returning
`dict[str, float]`, while `engine.health.assess` returns a full `HealthReport` whose fields map
almost exactly onto the table's columns. `InferenceVerdict` carries no health at all.

So three surfaces have no data behind them: `StationSummary.health`,
`StationDetail.health_by_variable` and the whole of `/stations/{id}/health`. The station half of
P7.4c cannot be honest until something persists what `assess` already produces.

**And there is a contract mismatch underneath it that ADR-0041 foresaw.**
`VariableHealth.degradation_risk` is a **float in [0, 1]** in the frozen contract — the fixture
invented 0.62, 0.08, 0.11 — while §12.3's actual output is the three-level `DegradationRisk` enum,
and the database column is `String(8)` holding `'LOW' | 'MEDIUM' | 'HIGH'`. ADR-0041 decision 5
deliberately kept `DegradationRisk` out of `app.schemas.common` so that a contract change would not
arrive as a side effect of an engine item. The bill for that is now due: mapping the three levels
onto floats would put invented numbers on a surface, which §14.6 forbids, and widening the field is
a deliberate move of a frozen contract. **This needs a human decision and is not taken here.**

**How it is verified.** Fifteen tests in `backend/tests/integration/api/test_alerts.py`, each
written before the code that passes it and each watched to fail first. The list serves the alert
that was written and nothing else; an empty stream is a real answer rather than an error; every
filter §15.1 names narrows it, one case each; an alert with feedback reports the decision; the
latest decision wins while the earlier one survives in the table; two decisions in the same second
are broken by insertion order; the detail serves the stored verdict, reconstructed to an equal
object; an unknown alert is 404 on both the read and the feedback route; and posting feedback makes
the alert acknowledged, asked of the list route rather than of the acknowledgement.

## ADR-0057 — degradation risk is a level, not a float: a contract change made on purpose

**Date:** 2026-09-21

**Status:** Accepted, by explicit human decision. **This is the first change to the frozen contract
that moves a field's type rather than its prose**, and it is breaking for generated clients.
Supersedes the `degradation_risk` half of ADR-0041 decision 5.

**Context.** `VariableHealth.degradation_risk` was frozen on Day 2 as a **float in [0, 1]**, and
the mock filled it with 0.62, 0.08 and 0.11. §12.3 does not produce a number. It produces three
levels — `LOW`, `MEDIUM`, `HIGH` — via `engine.health.assess`, and `sensor_health.degradation_risk`
is a `String(8)` column with a CHECK constraint naming exactly those three strings. Three
representations of one quantity, two of which agreed and one of which was invented before the
engine existed.

ADR-0056 §7 surfaced this when P7.4c went looking for the station routes' data source. It was
recorded there and deliberately not resolved, because both ways out cost something.

### 1. The two options, and why the float was the worse one

**Map the levels onto floats.** `LOW → 0.1`, `MEDIUM → 0.5`, `HIGH → 0.9`, or any other triple.
This keeps the contract byte-stable and is the smaller diff.

It is also fake precision on an API surface, which is what §14.6 exists to stop. A float in [0, 1]
tells a client that 0.62 and 0.58 are different answers; §12.3 has no fourth level between MEDIUM
and HIGH, so they are the same answer wearing different numbers. The chosen constants would appear
in the UI, in the deck, and in anything generated from the contract, with nothing behind them but
the mapping table — a number nobody measured, which is precisely the pattern §1.1 forbids and
§14.6 gates. **The human's decision, verbatim: "We are not inventing fake floats to satisfy an
outdated contract."**

**Widen the field to the enum.** Larger diff, breaking for clients, and it makes the contract,
the engine and the database say the same thing.

### 2. Why this is not the failure ADR-0041 decision 5 guarded against

ADR-0041 kept `DegradationRisk` out of `app.schemas.common` on the grounds that a new enum there
would be "a contract change arriving as a side effect of an engine item". That was right, and the
guard worked: §12.3's health index shipped without quietly moving the freeze.

The distinction that matters now is **side effect versus decision**. The enum is moving into
`schemas/common.py` as the subject of its own ADR, with the human's explicit instruction, at a
phase boundary where the contract is being regenerated anyway — not as a quiet consequence of
building something else. ADR-0041's rule is upheld by the manner of the change, not violated by
its content.

**One thing ADR-0056 §7 got slightly wrong and this corrects**: the guard was never "the engine
must not import from `app.schemas`". It already imports `EvidenceChannel`, `QCFlag`,
`RootCauseType` and `Variable` from there. The rule was about *adding* to the contract, not about
direction of import.

### 3. One definition, imported, never transcribed

`DegradationRisk` is declared in `app.schemas.common` and imported by `app.engine.health`, which
re-exports it so every existing `from app.engine.health import DegradationRisk` keeps working. No
call site changed.

A second enum with the same three members would have been the easier edit and the wrong one: the
CHECK constraint transcribed into migration `0002` would then be pinned to whichever of the two a
writer happened to import, and the two could drift apart with nothing failing until a row was
rejected in production.

### 4. What moved in the contract, exactly

- **Added**: `components.schemas.DegradationRisk`, a string enum of `LOW | MEDIUM | HIGH`.
- **Changed**: `VariableHealth.degradation_risk` from `{"type": "number", "minimum": 0.0,
  "maximum": 1.0}` to `{"$ref": "#/components/schemas/DegradationRisk"}`.

No route, method, status code or `operationId` moved. **This is breaking**: a generated client
that typed the field as `number` will not compile against the new document, which is the intended
and desirable outcome — a client that silently kept treating levels as numbers is the failure this
change exists to prevent. Teammates generating from `contracts/openapi.json` need to regenerate.

The mock's own values changed with it, since a float no longer validates: the fixture-backed health
route now serves `HIGH`, `LOW`, `LOW` where it served 0.62, 0.08, 0.11. Those are still invented —
the route is fixture-backed until P7.4c-2 — but a level is at least the right *kind* of thing.

### 5. What this unblocks

`/stations/{id}/health` now has a contract its data source can actually satisfy, which was the
blocking half of ADR-0056 §7. **The other half is still open**: nothing writes `sensor_health`,
and `inference._health_for` computes §12.3's health only to discard everything except the number
while `assess` returns a whole `HealthReport`. Persisting that report is the remaining work before
the health route can be honest, and it is P7.4c-2's, not this ADR's.

**How it is verified.** Five tests in `backend/tests/unit/test_station_schemas.py`, each written
before the change and watched to fail first: the three levels validate and round-trip to the enum
member; **a float is refused**, which is the half that matters, because a field left permissive
would keep accepting the fixture's 0.62 and the mismatch would survive the rename; and the contract
enum is asserted to *be* the engine enum, `is`-identical, so a future copy cannot be introduced
without failing. Beyond them, `make contract-verify` is clean after regeneration, and the whole
suite is green.

## ADR-0058 — history and the network view leave the mock, and two inventions go with them

**Date:** 2026-09-21

**Status:** Accepted. P7.4c-2, first half — the two station routes that do not need §12.3's health.
**Moves the frozen contract by `description` fields only**; no route, field, type or `operationId`.

**Context.** ADR-0057 settled the contract question blocking P7.4c-2, but the *data* question
underneath it is still open: nothing writes `sensor_health`, so the three health-bearing surfaces
cannot be honest yet. History and network consistency do not touch health, so they go first — the
order the human set.

Both were fixture-backed, and both were fixture-backed in a way that hid something. That is the
interesting part of this unit; the wiring is ordinary.

### 1. History's mock was drawing a system that always agreed with itself

The handler walked backwards from a fixed instant emitting `28.0 + 4.0 * ((index % 24) / 24.0)` as
`expected` and that same value plus `0.3` as `observed`. Every chart any teammate drew against it
showed observed tracking expected to within a third of a degree, forever, at every station.

Nothing was wrong with that as a *shape* to build against, which is what §15.1 asked the mock for.
It becomes a problem at exactly this moment — the point where the route starts telling the truth —
because the truth looks nothing like it, and a reviewer comparing the two could reasonably conclude
the new one is broken.

**`expected` is now left empty rather than filled with something plausible.** The only per-row
expectation this system persists is the corrector's, and it exists only for rows a correction was
applied to. A dense `expected` needs the temporal forecast stored alongside health — the same gap
ADR-0056 §7 records, and the same fix will close both. An empty `expected` is a visibly missing
value; a generated curve is an invisible wrong one.

### 2. The window ends at the station's latest reading, not at `now`

The demo runs on vendored historical data with no live feed (§3). A window anchored to the wall
clock renders an **empty chart on a database full of readings**, and renders a *different* empty
chart every time it is asked. Anchoring to the record answers the question the operator is actually
asking — show me this station's last `hours` of data — and makes the route deterministic for a
fixed database, which is what the mock's determinism property was protecting in the first place.

A station that has been seeded but never reported is **not** a 404. It is a real state with an
empty series, and answering 404 would tell the operator the handle was wrong when it was not. The
existence check is therefore asked of `stations`, not of `observations`.

### 3. Downsampling buckets are anchored at the first row, and keep a real reading

Anchoring at `start` would make the bucket boundaries depend on `hours`, so asking for 24 hours and
48 hours of the same data would return two different sets of points across the overlap — the chart
would change shape for a reason that has nothing to do with the readings.

Each bucket yields its **first** reading rather than a mean. A bucket mean is a number nobody
measured, reported at an instant nobody observed, and `HistoryPoint` puts a timestamp directly
beside the value. `downsampled_from` carries the raw count, because a chart drawn from 3 points out
of 6 is a different claim from one drawn from all 6.

The verdict is joined through the **latest** verdict per observation, since
`(observation_id, model_version)` is unique rather than `observation_id` alone (ADR-0053 §4): a new
bundle re-judging an old reading writes a second verdict beside the first, and an unordered join
would show whichever the planner reached first.

### 4. The network view was ignoring the variable it was asked about

`GET /stations/network-consistency?variable=pressure` returned **temperatures**. The handler read
`fixtures.NETWORK_TEMPERATURES` unconditionally and echoed the requested `variable` back into the
response, so a client received values around 30 in a field it had every reason to read as hPa.
Nothing raised; both are floats, and the field was correctly labelled.

This is the third instance of the same shape in this phase — a well-formed answer that nothing
contradicts (ADR-0054's readiness string, ADR-0055 §2's unscorable verdict, ADR-0056 §4's
non-persisting acknowledgement). It is worth naming that they were all found the same way: by
making the thing real and asking it a question the mock had never been asked.

The variable now selects its column through a **fixed mapping**, not an f-string. FastAPI has
already validated it against an enum, so interpolating would be safe today; it is the habit that is
unsafe, because it survives the validation being relaxed.

### 5. "The same moment" is one instant, not a tolerance window

Readings are taken at the most recent instant *any* station reported, and only rows stamped exactly
that instant are returned. ADR-0008 is explicit that this view shows what the neighbours read at the
same moment; widening to a tolerance window would quietly turn it into a comparison of readings
taken at different times, which is the one thing it is not allowed to be.

Stations absent from that instant are simply absent, and `reporting_stations` carries the count —
which is how the panel can say the network was quiet rather than implying it was unanimous. An
empty database yields `reporting_stations: 0` and `sufficient_coverage: false`, not a crash and not
a confident zero.

### 6. What was retired, and what was adapted instead

`/api/v1/stations/AWS-042/history` and `/api/v1/stations/network-consistency` left the
byte-identical-across-calls list, with the reason written where they were. Both read the database
now, and `AWS-042` is not a station the vendored network contains, so the history path answers 404
rather than a fixture series.

`test_network_consistency.py` was **adapted, not retired** — the distinction matters and is worth
recording. The alert and ingest mock tests were removed because the behaviour they described had
ceased to exist. These tests describe ADR-0008's *rules* — z-scores withheld below the floor, a
withheld score null and never zero, the outlier carrying the largest deviation, no verdict fields on
the panel — and every one of those still holds. Only where their numbers come from changed, so the
file gained a fixture that writes the network into `observations` and every assertion stayed as it
was. The outlier station moved from `AWS-042` to `AWS-006`, a station that exists.

**How it is verified.** Nine tests in `backend/tests/integration/api/test_station_routes.py`, each
written before the code and watched to fail first. History serves the stored readings; downsamples
to the requested interval while reporting the raw count; carries the recorded anomaly score rather
than re-scoring; 404s an unknown handle; and returns an empty series, not a 404, for a station that
has never reported. The network view reads the stored readings, **answers about the variable it was
asked** — the test that pins the defect in decision 4 — withholds every z-score below the floor with
the note ADR-0008 requires, and says nobody reported on an empty database. Ten further tests in
`test_network_consistency.py` carry ADR-0008's rules unchanged against real rows.

## ADR-0059 — §12.3's health gets a writer: the report is kept, not reduced to its number

**Date:** 2026-09-21

**Status:** Accepted. P7.4c-2 remainder, first unit — the write path the list, detail and health
routes read from. **Does not move the frozen contract.** No route, field or type changes.

**Context.** ADR-0057 settled the *shape* of health on the wire; the blocker left standing was the
*data*. P7.3 built `sensor_health` and nothing wrote it. `inference._health_for` called
`engine.health.assess` once per variable per window, received a whole `HealthReport` — health,
penalties, a Theil-Sen drift with Sen's interval, a risk level and an outlook — and returned only
the number. Every field the table has a column for was computed on every ingest and thrown away.

### 1. `infer_window` returns the reports; `infer` is unchanged

`services.inference.infer_window` returns a `WindowInference(verdicts, health)`, where `health` is
the `HealthReport` per measured variable. `infer` delegates to it and returns `.verdicts`, so every
existing caller and every test that pins `infer` is untouched — and a test pins that the two return
identical verdicts.

The frozen `InferenceVerdict` carries health only indirectly, through trust. The alternative —
recomputing health in ingest from the verdicts — would be a second health with the same name, fed
by different inputs, and the first time the two disagreed there would be no way to say which the
record meant.

### 2. Written once per window, at the window's last instant

Health is a property of the scored window, not of each row in it: `assess` produces one report per
variable over the whole window. Ingest therefore writes **one row per variable per scored window**,
stamped `computed_at` = the latest reading in the batch. Writing it once per row would store one
report under several timestamps, and the drift slope later fitted across the series would be
fitted across copies of itself.

The stamp is the reading's instant, never the wall clock, for the reason ADR-0058 §2 gives: the
demo runs on vendored historical data (§3).

The write sits **after every refusal** in `_score_station`. A station with no `sensor_health` rows
is therefore one that was never assessed — the "did not look" state the P7.4c trap note says every
read route must be able to tell apart from "nothing to report". A test pins that a refused reading
writes none.

### 3. Three translations in `repositories/health.py`, and only three

- **Units.** Theil-Sen runs over positions on the hourly grid, so its slope and interval are per
  hour; the column is `drift_slope_per_day`. They are scaled in one place. Storing the raw slope
  would understate every drift by a factor of a day's hours, and nothing would raise.
- **An unfitted slope is null across all four drift columns.** `theil_sen` reports "could not fit"
  as `slope=None` with a zero-width `(0.0, 0.0)` interval and `significant=False`. Copying that
  would store a confident interval around nothing; the column's own docstring and §20.1 both say a
  null slope is a different statement from a slope of zero.
- **The integer is floored, never rounded**, on trust's rule (`engine.trust._to_scale`). §12.3's
  risk rule reads a boundary at 60, and a stored 60 must mean health reached it.

Risk, `hours_to_threshold` and the penalties are stored as the engine stated them.

### 4. What this does not yet store, recorded so it is not mistaken for a decision

- **The outlook's interval** (`DegradationOutlook.low`/`high`) and its `basis` have no column. The
  contract's `DriftEstimate` carries only `time_to_threshold_hours`, so nothing reads them today.
  §20.1 requires time-to-threshold to travel *with* a CI; when a surface presents it, the interval
  needs a column, and that is a migration plus an ADR, not a quiet addition here.
- **The temporal forecast** is still not persisted, so history's `expected` stays empty
  (ADR-0058 §1). It is the same gap, but a different table and a different grain — one forecast
  per row, not one report per window — and is left to its own unit.

### 5. Found along the way

`services/inference.py` is over §0's 400-line module ceiling, and was before this unit. It is not
split here: CLAUDE.md forbids refactoring outside the current task. It is recorded in STATE.md as a
task for P7.7's phase-end review, which is where §22 schedules structural work.

## ADR-0060 — "never assessed" gets a value: the station summary's three figures become nullable

**Date:** 2026-09-21

**Status:** Accepted — **a human decision**, taken 2026-09-21, applied in P7.4c-2's station-list
unit. **Moves the frozen contract, and is breaking for generated clients**: `StationSummary.status`,
`.health` and `.trust` change from required to nullable. Nothing else in the contract moves.

**Context.** With ADR-0059, `sensor_health` has a writer, so the station list can read real health.
Making it real raised the question the Day-2 contract had no answer for: **what does the grid show
for a station nobody has assessed?** The vendored network is seeded before anything is ingested,
and ingest stores readings it refuses to score (ADR-0055), so "registered but never scored" is not
an edge case — it is every station on a fresh database, and any station with too little history.

All three fields were required. The options put to the human were:

1. **Make them nullable; null means never assessed.** Chosen.
2. **Omit unassessed stations from the list.** Rejected: it hides stations that exist, and a fresh
   database would render as an empty network — the P7.4c trap, the other way round.
3. **Fill a default.** Rejected: NORMAL, 100 and 100 are each a confident claim about an instrument
   nobody has looked at, and indistinguishable on the wire from a station that was examined and
   cleared. It is ADR-0055 §2's well-formed answer built from nothing, moved to a grid cell.

The human first approved nullable `health` and `trust`; `status` was raised separately, because a
required `Severity` forces a never-scored station to read NORMAL, and was approved as nullable on
the same rule.

### 1. Station health is the worst variable's latest point

§12.3 defines health per variable and does not say how the grid's single number is formed. **The
human chose the minimum** over a mean: §12.3's own example is a healthy barometer beside a dying
hygrometer, and a mean puts that station in the healthy band on the one screen meant to show it.
It is also the rule `status` already states ("worst live severity"), so the two grid figures agree
about which direction they err in.

"Latest" is per variable first, then the minimum: an old low point for a sensor that has since
recovered does not keep the station red. The per-variable breakdown stays on the health route.

### 2. Status and trust come off the station's latest verdict

Newest instant first, then newest row — the tie-break history already uses (ADR-0058 §3), so a
reading a second bundle re-judged reports the newer bundle's answer. Trust is the verdict's stored
`trust_station`, which §12.4 already defines over the station's recent window; recomputing it here
would be a second station trust with the same name.

### 3. What each null means, so the frontend can say it

| Field | Null when |
|---|---|
| `last_reported_at` | the station has never reported (already nullable since Day 2) |
| `status`, `trust` | no verdict exists for it — never scored, including refused |
| `health` | no `sensor_health` row exists — never assessed (ADR-0059 §2) |

A reporting-but-refused station has `last_reported_at` set and the other three null, which is the
distinction an operator needs: the instrument is talking, and the system has not yet earned an
opinion about it. **The grid must render null as "no data", never as healthy.**

### 4. The mock's list is retired

`fixtures.STATIONS` stops backing the list, and with it the invented handles (`AWS-042` and
friends) leave it. `/api/v1/stations` leaves the mock-determinism test with a comment, as history,
alerts and readiness did before it — its answer now depends on what was ingested. The fixture is
still used by the detail and health routes, which are the remaining units of P7.4c-2.

## ADR-0061 — the detail and health routes leave the mock, and four fields with no source are decided

**Date:** 2026-09-21

**Status:** Accepted — **four human decisions**, taken 2026-09-21. Completes P7.4c-2: every station
route now reads the record. **Moves the frozen contract, and is breaking for generated clients**:
`StationDetail.pressure_reference` and `DigitalTwinProfile.observations_used` change from required
to nullable. Nothing else in the contract moves.

**Context.** The detail and health routes were the last two station routes on `fixtures.py`. The
detail mock gave every station a 52 560-row twin fitted a week ago; the health mock gave every
station a failing thermometer with an invented drift, a HIGH risk and a maintenance note. Most of
what they return maps directly onto a real source. Four fields had none, and each was put to the
human rather than filled.

### 1. What each field reads

| Field | Source |
|---|---|
| `StationDetail.station` | ADR-0060's summary |
| `StationDetail.pressure_reference` | the station's latest reading |
| `StationDetail.health_by_variable` | the latest `sensor_health` point per variable |
| `DigitalTwinProfile.residual_scale` | the bundle's `sigma_r` for the three measured variables |
| `DigitalTwinProfile.trained_at` | the bundle manifest's mtime, as `/models/status` reports it |
| `StationHealth.current` | the latest point per variable, with drift, interval and risk |
| `StationHealth.series` | every point in the window of §3, grouped by instant |
| `StationHealth.maintenance_recommendation` | the rule of §4 |

`drift` is null when the slope was not fitted — the null ADR-0059 §3 stores — never a zero slope
with a zero-width interval. Vapour pressure's `sigma_r` is in the bundle for §12.1's tree but is
derived, and `Variable` has no member for it (§2), so it is not on the surface.

### 2. Two fields become nullable (human decisions)

- **`pressure_reference`: null when the station has never reported.** The reference is a property of
  readings — ingest accepts either — and the only honest source is the latest one. Falling back to
  MSL was offered and rejected: DATASET_CARD confirms MSL for the vendored Meteostat network, but a
  default would state a fact about readings that do not exist, and would be wrong for a live feed
  sending STATION.
- **`observations_used`: null — not recorded.** The bundle does not store how many rows a twin was
  fitted on. Zero would claim a twin fitted on nothing; counting stored readings was offered and
  rejected as a different quantity under a name that says "used to train". **Recording the fit
  size in the bundle is a follow-up** (a training-runner change and a retrain), not part of this.

`diurnal_amplitude_c` was already nullable and stays null for the same reason: the bundle does not
record it, and computing it from stored readings would describe the record, not the twin.

### 3. The series is the 7 days ending at the station's latest point (human decision)

One point is written per scored batch (ADR-0059 §2), so an unbounded series grows with the record.
The route has no window parameter; adding `?hours=` was offered as an additive contract change and
the human chose the fixed window instead. It is anchored to the station's latest health point, not
the clock, for the reason ADR-0058 §2 gives history. `SERIES_WINDOW` in `repositories/health.py`
is the one place it is stated.

### 4. Maintenance is recommended at HIGH risk only (human decision)

One sentence naming each variable at HIGH degradation risk; null otherwise. §12.3 raises MEDIUM
for any significant drift or anomaly penalty, so a note at MEDIUM would fire often enough to be
ignored; HIGH is a significant drift *and* low health. The sentence recommends a visit and
contains no date (§20.1). The rule lives in `api/v1/station_views.py`, not inline in a handler.

### 5. Never assessed is 200 and empty, unknown is 404

A registered station with no `sensor_health` rows answers the health route 200 with empty
`current` and `series` and a null recommendation — it exists, and nothing has been said about it.
An unknown handle is 404, now checked against the `stations` registry rather than the fixture's
list, which also retires `AWS-042` and friends from both routes.

`fixtures.station_detail` is deleted; nothing calls it. `fixtures.STATIONS_BY_ID` stays, because
FaultLab's inject route still validates against it — that is P7.6's to replace.

## ADR-0062 — an alert is a fault episode, and it closes when the sensor recovers

**Date:** 2026-09-21

**Status:** Accepted — **three human decisions**, taken 2026-09-21. P7.5, the alerting half (the
feedback route shipped with P7.4c-1, ADR-0056). **Moves the frozen contract additively only**:
`AlertSummary.closed_at` (nullable), an `AlertStatus` enum, and an optional `?status=` filter on
`GET /alerts`. No field is removed, retyped or made required, so existing clients keep working.
Adds migration `0003` (`alert_closures`).

**Context.** Until now `services/ingest.py` raised one alert per flagged verdict and nothing ever
ended one. A ten-hour drift put ten alerts in the Command Centre; a recovered sensor's alerts stayed
in the "active" stream for ever. §16.1's matrix asks for the opposite on both counts — "sensor
recovers after fault window: health recovers, alert closes" — and neither the contract nor the
schema could say an alert had ended.

### 1. Detection is unchanged; the stream counts episodes

The per-reading flag is still `score >= bundle.threshold` on the damped score (ADR-0051), and every
false-alarm number in `benchmarks/results/` still describes that flag. What changed is how many
*alerts* a run of flags becomes. **An alert count is therefore not a false-alarm count**, and must
not be reported as one: FAR stays a per-flag measurement.

### 2. One alert per episode, per faulty variable (human decision)

While a station has an open alert for a variable, a further flag on that variable extends it and
writes nothing. A flag on a different variable opens its own alert — a thermometer fault and a
hygrometer fault are two things to fix and two things an operator may decide differently about.
"Per station" (one alert whatever the variable) and "per reading" (no grouping) were offered and
rejected. A flag the tree could not attribute (`faulty_variable` null) is its own key.

The alert keeps the verdict it was raised from — the episode's first flag. Later flags in the
episode are stored as verdicts and visible in history, but do not update the alert (§13.3), so an
episode that escalates from WATCH to CRITICAL shows its opening severity. **Recorded as a known
limit**, not a decision: surfacing an episode's worst severity needs a read-side derivation and is
not in this unit.

### 3. Closing: after `CLEAN_VERDICTS_TO_CLOSE` clean verdicts (human decision)

An open alert closes once `CLEAN_VERDICTS_TO_CLOSE` consecutive verdicts at the station follow the
last flag on its variable. The value is a **threshold we chose**, stated once in
`services/alerting.py`: one would let an intermittent fault open and close an alert every hour.
"First clean verdict" and "health recovers" were offered and rejected — the second because §12.3's
health is an EWMA and would hold an alert open long after the sensor was fine. This is a deliberate
reading of the matrix row: the *alert* closes on recovered readings, and health recovers on its own
schedule beside it.

- **Counted in verdicts, never wall hours.** A station that goes silent has not recovered, it has
  stopped talking; a clock-based rule would close its alert anyway.
- **Per variable.** A flag on another variable does not hold this alert open.
- **A relapse restarts the count**, and a flag after closure is a new episode and a new alert —
  never a reopened one. `alert_closures.alert_id` is unique for that reason.
- **Scoped to the bundle version**, so a reading re-judged by a second bundle is not counted twice.
  An alert raised by an older bundle has no flag under the current one, and counts from its own
  raising instant.
- **Order matters.** Ingest now alerts on a batch in observed order, not submission order; a batch
  sent newest-first would otherwise count readings "after" a flag that were in fact before it. A
  test submits one newest-first.

### 4. Closure is a row, never an UPDATE

`alerts` is append-only (§13.3), so its end cannot be a column on it: a nullable `closed_at` could
only be filled by the UPDATE its trigger forbids. Migration `0003` adds `alert_closures` —
`alert_id`, `closed_at` (the instant of the reading that completed the run, not the wall clock, so
a replay closes where it did live) and `clean_verdicts` — with its own append-only triggers.
`closed_at` on the contract is derived from it on every read, exactly as `acknowledged` is derived
from `feedback` (ADR-0053 §2).

### 5. The feedback half is not re-opened

`POST /alerts/{id}/feedback` and the derivation of `acknowledged`/`human_decision` shipped in
P7.4c-1 (ADR-0056), which the P7.3 note permitted. Feedback and closure are independent: an
operator may confirm an open alert or mark a closed one a false alarm, and neither affects the
other. P7.5 is complete with this unit.

## ADR-0063 — the live socket relays what ingest committed, and a slow client is told it fell behind

**Date:** 2026-09-21

**Status:** Accepted. P7.6a, the first of three P7.6 units (the human split P7.6 into 6a live hub,
6b stream simulator, 6c FaultLab inject). **Does not move the published contract**: `LiveFrame` was
never in OpenAPI (a WebSocket cannot be), and its fields are unchanged — it moves from
`api/v1/ws.py` to `schemas/live.py` so `services/` does not import from the API layer.

**Context.** The Day-2 socket sent the canonical verdict, one invented alert and a heartbeat, then
closed. Nothing the system decided ever reached it. §16.1's last matrix row — "WebSocket client
disconnects mid-stream: server survives, no leak" — had no server to survive.

### 1. One hub per process, published into after commit

`services/live.LiveHub` lives on the `Runtime`. Ingest's route publishes **after** the transaction
that recorded the verdicts has committed (`publish_outcome`), so no client ever sees a verdict or
an alert change that was then rolled back. `apply_alerting` now returns an `AlertingOutcome`
(raised, closed) instead of publishing itself for the same reason, and `IngestOutcome` carries the
changed alert ids out of the transaction. Verdicts are published first, in observed order; then
each changed alert, re-read so the frame carries its committed state — including `closed_at`, so
the stream shows an alert closing, not only opening. `publish_outcome` is a service function rather
than route code because 6b's simulator ingests without going through the route.

### 2. Publishing never waits; dropped frames are visible

Each subscription has a bounded queue. When a client falls behind, the **oldest** frame is dropped
and counted. Blocking instead would let one idle browser tab stall ingest for the whole network.
Frames are numbered per subscription *at publish time*, dropped ones included, so the client sees
exactly the gap `LiveFrame.sequence` has promised since Day 2 ("gaps mean dropped frames"). The
capacity and heartbeat interval are constants in `services/live.py`, not measurements.

### 3. The subscription is released however the connection ends

The socket runs two tasks — relay frames (with a heartbeat after silence), and wait for the client
to leave — and whichever ends first ends the connection. The unsubscribe is in a `finally`. A test
disconnects mid-stream and asserts the handler finished cleanly, the hub holds no subscribers, and
a later publish to nobody succeeds: §16.1's row, automated.

### 4. A refused reading broadcasts nothing

A row ingest refuses to score produces no frame — not a NORMAL, not a placeholder. The live stream
inherits ingest's rule (ADR-0055) that nothing is said about a reading that was not assessed.

## ADR-0064 — the stream simulator replays the committed demo year through ingest

**Date:** 2026-09-22

**Status:** Accepted. P7.6b, the second of three P7.6 units. The human decided the simulator
runs **in-process and config-gated** (off by default and in tests); this ADR records how.
**Does not move the published contract.**

**Context.** §19's demo is a live stream, and §3 forbids the internet in it. Nothing loaded vendored
readings into the database — only stations are seeded — so the first reading anything streamed
would be refused by ingest for want of `CONTEXT_HOURS` of history (ADR-0055).

### 1. The source is the committed station-year, replayed through ingest

`services/stream.StreamSimulator` reads one station's Parquet — by default
`data/demo/AWS-001-2024.parquet` (§6.3) — and sends it a reading at a time through the same
`ingest` a real station's readings go through, then `publish_outcome` (ADR-0063). It scores
nothing itself. A file holding more than one station is refused: interleaving two is a replay of
neither. Readings keep their **recorded timestamps**; restamped to "now", a 2024 reading's weather
would sit under a date it never happened on and every cyclic feature would judge the wrong season.

### 2. It backfills context, unscored, before it streams

The first `CONTEXT_HOURS` readings of the file are stored directly, never scored — they are the
record the stream is judged against, not part of it. The first streamed reading is therefore one
ingest can score. `CONTEXT_HOURS` is ingest's own, derived from the feature library, so this moves
with it.

### 3. It resumes rather than replays, and stops at the end

Observations are append-only (ADR-0005), so the simulator starts after the latest instant already
stored for its station; a restart continues the stream. At the end of its file it stops — wrapping
around would resend recorded instants, which ingest refuses as duplicates.

### 4. It starts only when it could be scored, and a failure says why

`SKYGUARD_SIMULATOR_ENABLED` (default false), `SKYGUARD_SIMULATOR_SOURCE` and
`SKYGUARD_SIMULATOR_INTERVAL_SECONDS` configure it; `create_app(stream=...)` overrides them. It is
not started with no bundle loaded, a source that cannot be read, or a station the bundle holds no
fitted state for — a stream of refusals is not a demo — and each reason is logged. It runs as a task
on the serving loop, cancelled before the engine is disposed. A failure mid-stream stops it and is
logged with its traceback, never left inside an unawaited task. `Runtime.stream` is the simulator
or None: the question 6c's inject asks before answering 409.

The pace (two seconds per recorded hour) is a constant for watching, not a measurement.

**Known limits, recorded not decided.** The backend image copies only `backend/`: it ships neither
`data/demo/`, a bundle, nor a station seed step, so the simulator runs locally today and not yet
under `docker compose up` — P9's packaging work. And the channels are fitted on the whole of
`data/raw/`, which contains the demo year, so the replay demonstrates the pipeline, not
out-of-sample skill; no benchmark number is drawn from it.

## ADR-0065 — FaultLab's inject button faults the running stream's upcoming readings

**Date:** 2026-09-22

**Status:** Accepted. P7.6c, the last of three P7.6 units. The human decided `POST
/faultlab/inject` with no stream running is **refused with 409**. **The published contract's
shapes and status codes do not move**; the route's OpenAPI *description* does, because it is the
handler's docstring and that now describes what the route does (regenerated with `make contract`).

**Context.** The Day-2 route acknowledged an injection against the fixture station list and did
nothing — the failure its own docstring named as the worst available at a judging table.

### 1. The fault is applied to the readings not yet sent

`StreamSimulator.inject` runs §9.1's injector (`faultlab.injectors.inject`) over the replay source
with its window opening at the **next unsent reading**. The faulted readings then go through
ingest like any other, so what the dashboard shows is the detector catching them, not a flag the
button set. Readings already sent are never touched (ADR-0005); every injector leaves rows before
its window alone, and a test pins it. Magnitude is `sigma_r` from the bundle's `scales` — the
values the sealed suites are parameterised by — so a live gross spike is the size of a benchmarked
one. The window's length is `duration_minutes` when given, else §9.1's `duration_for`. A
calibration offset is permanent, so its ack says `ends_at: null`. Injections stack: a second one
applies to the already-faulted source. The seed defaults as before, and the same request at the
same stream position faults identically (§9.2).

### 2. The refusals

- **404** — the station is not in the `stations` registry. `fixtures.STATIONS_BY_ID` is deleted;
  its last caller was this route.
- **409** — no stream is running, the stream is another station's, or it has no readings left.
  A 202 there would acknowledge a fault nothing will ever send.

Neither refusal is listed in the OpenAPI document, exactly as the Day-2 404 was not: declaring
them with `responses=` would move the contract, which this unit does not do.

The Day-2 test `test_faultlab_inject_is_replayable_by_seed` asserted a 202 for a fixture-only
station with no stream running, which both refusals now contradict. Its property — same seed,
same output — is kept in `test_faultlab_inject.py`, asserted on the faulted readings themselves
rather than on two identical acks.

### 3. What this unit leaves alone

`GET /faultlab/scenarios` still serves the fixtures. The real `benchmarks/scenarios/scenarios.yaml`
marks every scenario `sealed: false` — sealing is a property of a *suite* (§9.3), not of a scenario
— while `test_sealed_scenarios_are_flagged_in_the_listing` asserts the listing flags some as
sealed. Resolving that is a contract question for the human, recorded in `docs/STATE.md`, not
something to settle by changing a test. *(Resolved by ADR-0066.)*

## ADR-0066 — the scenario listing is every scenario FaultLab ships

**Date:** 2026-09-22

**Status:** Accepted. Resolves ADR-0065 §3's open question; the human decided to **include every
scenario** and left the rest to this ADR. **The published contract does not move** — same shape,
and the route's description is unchanged (its explanation is a code comment, not a docstring).

1. **`GET /faultlab/scenarios` serves `benchmarks/scenarios/scenarios.yaml`** through
   `load_scenarios` — the definitions the dev/val/test suites are built from. The button now
   offers all nine §9.1 fault types, and nothing the benchmarks never saw. The four invented
   fixture scenarios, and `fixtures.SCENARIOS`, are deleted.
2. **No listed scenario is sealed, and that is the truthful answer.** Sealing belongs to a
   *suite* (§9.3: `test`, by seed range), not to a scenario definition; the fixtures had invented
   a "sealed-test-suite" scenario to show the flag. The sealed suite stays unreachable from the
   button because inject takes no suite or seed range at all. The Day-2 test asserting some
   listed scenario is sealed is replaced, with the human's say-so, by one asserting none is and
   the listing is non-empty; two new tests pin that the listing equals the YAML and covers every
   fault type.
3. **Suites are not added to the listing.** That would move the contract for a list nothing on
   the demo path reads.

**Known limit, recorded not decided.** The backend image copies only `backend/`, so
`benchmarks/scenarios/` is not in it and the listing would fail there — the same P9 packaging
gap as `data/demo/` (ADR-0064).

## ADR-0067 — P7's phase-end review: one defect fixed, one contract move, one eviction

**Date:** 2026-09-23

**Status:** Accepted. §22's phase-end review for **P7 · Backend service**, over `app/services/`,
`app/api/v1/` and `app/db/repositories/` — about 3,900 lines. The P4 and P6 precedents (ADR-0029,
ADR-0048) are followed: every finding is either fixed before the tag or recorded here with the
reason it was not. §1.1's stub scan is clean — no `TODO`, `FIXME`, `pass  # implement later` or
`NotImplementedError` anywhere in `backend/`, `scripts/` or the `Makefile`.

**Five findings. Two fixed, one withdrawn on inspection, two carried forward.**

1. **`injection_id` did not identify an injection — fixed.** `POST /faultlab/inject` built it as
   `INJ-{seed}-{station}-{starts_at}`. `StreamSimulator.inject` does not advance the cursor, so
   two injections fired between two stream steps open at the same reading; with no seed supplied
   they share the default too. A temperature SPIKE and a pressure DRIFT therefore came back as
   one string — reproduced before the fix as `INJ-20260915-AWS-001-20200108T0100Z` for both — and
   the id omitted exactly the two fields that tell them apart. The schema's own docstring calls
   this field "how to identify it later". `Injection` now carries an `ordinal`, counted per
   stream from one, and the id leads with it. The ordinal resets when the stream does, which the
   dataclass states: it is process state, not a record. Caught by a test written before the fix
   and watched failing.
2. **The `reporting` query parameter is removed, and the contract regenerated.** It let any
   caller truncate the network-consistency readings *after* the query, so the panel reported
   fewer reporting stations than the record held and withheld every `robust_z` as "insufficient
   network coverage". It was published in `contracts/openapi.json` and reachable by anyone,
   while its only callers were three tests. A route that under-reports on request is the precise
   failure ADR-0054 and ADR-0055 removed from the rest of this surface, and a parameter carrying
   the word "pretend" in its published description does not belong in a frozen contract.
   **This is a breaking contract move** — the third in P7, after ADR-0060 and ADR-0061 — and the
   human took it. The three tests now produce a thin network by *writing* one: readings at a
   later instant than the full network, which moves the instant the route answers for. The
   zero-reporter case is a station that reported with its thermometer dropped, which also
   exercises the `IS NOT NULL` filter the route relies on. The rewritten tests assert
   `reporting_stations == n`, which the old ones could not.
3. **`app/api/v1/fixtures.py` is moved to `backend/tests/integration/api/canonical_fixtures.py`.**
   Its last application import went with P7.6c, leaving 273 lines of invented alerts, stations
   and a canonical verdict inside the production package — shipped in the image, one import away
   from a handler serving fiction again. Nothing about it changed except where it lives and
   which three test modules import it.
4. **`GET /alerts` is unbounded — recorded, not fixed.** `list_alerts` filters in the database
   and then returns every matching row; the frozen contract carries no `limit` or `offset`. The
   repository's own docstring argues that this is the one table that grows with every flagged
   reading at every station, and then returns all of it. Fixing it properly means adding
   pagination to the contract, which is a fourth breaking move and belongs with the frontend
   that will page it. **Carried to P8.**
5. **Readiness detail — withdrawn as a finding.** `/api/v1/health` returns raw exception text and
   the model directory path on an unauthenticated route. On inspection this is a decision the
   project already took and wrote down: `services/runtime.py` argues that a process reporting
   `model_registry: not ready` *with the reason* is one an operator can ask what is wrong over
   HTTP. The whole API is unauthenticated by design (§3 — localhost, no internet), so this
   exposes nothing a caller could not already reach. It is a **P9 deployment note**, not a
   defect, and is recorded as such rather than "fixed" against a deliberate choice.

**The carried-in split is done and is its own commit** (ADR-0059 §5): `services/inference.py`,
803 lines against §8's 400-line ceiling, is now the package `services/inference/` — `scoring`,
`correction`, `verdict`, `parts`, and the composition in `__init__`. A package rather than
sibling modules, so the import path is unchanged and no caller moved; `contract-verify` matching
across it is the evidence that it was a move and not a redesign.

## ADR-0068 — `AWS-042` is a documentation placeholder, and P8 binds it to a real station

**Date:** 2026-09-23

**Status:** Accepted. Supersedes a claim made in the first draft of `docs/P8_FRONTEND_SPEC.md`
(committed at `f9fe063`) that §19 contained a factual error. It did not. The error was the
agent's.

**The claim that was wrong.** P7's phase-end work deleted `api/v1/fixtures.py`, which invented
stations at `AWS-042` and `AWS-063`. From that, the agent concluded that §19's *"One station
carries the narrative (`AWS-042`)"* was a reference to a deleted fixture and proposed correcting
ROADMAP. The human declined the edit. On re-examination the human was right.

**The evidence.** `AWS-042` appears in eight places in this repository and seven are
unambiguously illustrative:

- `engine/units.py` — the docstring on identifier format, *"The zero-padded identifier, e.g.
  ``AWS-042``"*, and the adjacent note that `aws-042` alongside `AWS-042` creates two stations out
  of one (ADR-0011's defect 3).
- `api/v1/stations.py` — the OpenAPI `station_id` parameter description, *"Station handle, e.g.
  AWS-042"*, which is part of the frozen contract.
- `engine/attribution.py` and `schemas/inference.py` — the narrative that converts *"an anomaly
  occurred at AWS-042"* into an actionable instruction.
- `engine/simulator/generator.py` and ROADMAP §6.4 — the CLI usage example,
  `--station AWS-042 --days 365 --seed 42`.
- ROADMAP §12.2 — the same attribution illustration.
- ROADMAP §15.1 — the worked example payload.

**`AWS-042` is this project's documentation placeholder**, used consistently across roadmap,
schemas, engine docstrings and the published contract. §19 uses the same convention, and could not
have done otherwise: §19 predates §6.1's acquisition, so no real handle existed to name.

**Decision.**

1. **ROADMAP is not edited.** There is nothing to correct.
2. **P8 binds the placeholder** to **`AWS-001`, New Delhi / Palam** — continental plains, already
   the station `StreamSimulator` replays, and the strongest carrier for §19's recorded-heatwave
   beat in the 2021–2024 vendored window. The binding is one named constant in the frontend plus a
   line in the demo notes, so it is stated once and cannot drift.
3. **The placeholder stays a placeholder everywhere else.** No docstring, contract description or
   CLI example changes. Replacing an illustrative handle with a real one would imply the example
   describes a specific station, which is worse documentation than the placeholder.

**Two alternatives rejected, and the second reason is the load-bearing one.**

- **Re-id an existing station to `AWS-042`.** The handle is embedded in data manifests, checksums
  and the sealed FaultLab `test/` digests. §1.1 forbids modifying sealed artefacts, and the
  provenance of every evaluation result depends on those digests.
- **Vendor a real tenth station named `AWS-042`.** This was the agent's own earlier recommendation
  and it was bad. Adding a station adds a row to `data/MANIFEST.json` and therefore changes the
  **dataset manifest hash recorded in every benchmark provenance block** (§14.6). Every future
  re-run would cease to match the committed runs, breaking the property this project has held
  since P3 and restated at every phase gate: every measured number on the record has been
  reproduced at a later commit than the run that produced it. That property is the project's
  strongest evidence claim, and it would have been spent on a naming preference.

**The general rule this leaves behind.** Before treating a roadmap statement as an error, check
whether the token is used illustratively elsewhere. ADR-0014 and ADR-0015 corrected genuine
roadmap errors — §6.1's ISD-Lite quality-flag claim, §9.1's unreachable MULTIVARIATE example — and
both were established by checking the primary source first. This one was not, and the human caught
it.

## ADR-0069 — the frontend dependency floor

**Date:** 2026-09-23

**Status:** Accepted. P8.1 task 2. §1.1 requires a one-line justification per dependency; these
are the ones `create-next-app` introduced, pinned in `frontend/package-lock.json`. The number was
planned as ADR-0070 with the India boundary at ADR-0069, but the boundary is blocked on a human
download (Survey of India's portal requires a login), and an append-only log does not hold a
number open. The boundary takes the next free number when it lands.

**A divergence from ROADMAP §7, recorded as CLAUDE.md requires.** §7's stack table names
Next.js 15. The scaffold is pinned exactly to the current 16 release instead, and the 15 line was
tried first and rejected on evidence: on the 15 backport line `npm audit` reports a high-severity
PostCSS advisory bundled inside `next` whose only fix is the 16 major, and the flat ESLint config
the scaffold generates does not resolve against `eslint-config-next` 15. On 16 the audit is clean.
§7's reason for the row — App Router, TypeScript strict, Tailwind v4 — holds unchanged on 16; the
major number in the table recorded what was current when it was written, not a requirement of its
own. `next` and `eslint-config-next` are pinned exact (no caret) so the lockfile and the manifest
agree on the major.

**Runtime dependencies.**

- `next` — §15.1's chosen framework; `output: "standalone"` is what `frontend/Dockerfile`'s
  runtime stage copies.
- `react`, `react-dom` — required peers of `next`; not a separate choice.

**Build and tooling dependencies (devDependencies, never shipped in the standalone output).**

- `typescript` — §8: the frontend consumes types generated from `contracts/openapi.json`, which
  only means something under a type checker.
- `tailwindcss`, `@tailwindcss/postcss` — §15.4's styling layer; design tokens (P8.1 task 4) are
  exposed through it, so a colour literal outside `tokens.css` is a review finding.
- `eslint`, `eslint-config-next` — `make ci` runs `npm run lint`; the Next config is the rule set
  that knows App Router conventions.
- `@types/node`, `@types/react`, `@types/react-dom` — type declarations for the three runtimes
  above; no behaviour of their own.

**What the scaffold also brought, and what was kept.** The generated `layout.tsx` loads Geist through
`next/font/google`, which downloads at build time — a §3 violation. It is left in place for one
task on purpose: P8.1 task 4 replaces it with self-hosted Inter, and its offline test needs a real
Google reference to fail against first. It must not survive task 4.

## ADR-0070 — the frontend's API types are generated, and drift fails `make ci`

**Date:** 2026-09-23

**Status:** Accepted. P8.1 task 3.

**Dependency (devDependency, build-time only).**

- `openapi-typescript` — generates the typed client from the frozen contract; §8 and ADR-0010
  forbid hand-written API types.

**The gate.** `npm run gen:api` writes `frontend/src/lib/api/generated.ts` from
`contracts/openapi.json`, and `make frontend-contract-verify` (a `ci` prerequisite, run before
lint and build) regenerates it and fails when the result differs from the tracked file. It is the
frontend twin of `contract-verify`: that one pins the document to the app, this one pins the
client to the document, so a contract move that is not carried into the frontend cannot merge.

**A correction to the plan's own proof step.** The plan proved the gate by appending a line to
the working copy of `generated.ts` and expecting failure. That exits 0, correctly: the gate
regenerates before it compares, so a hand edit to the working copy is simply overwritten. The
drift the gate exists for is a *tracked* client that no longer matches the contract, and that is
what was exercised instead — a stale copy staged, the gate exits non-zero naming the file;
regenerated and restaged, it exits 0. The same property means the gate compares against the
index, so the generated file must be tracked for it to mean anything; an untracked
`generated.ts` has no diff and would pass silently.

## ADR-0071 — design tokens, bundled type, and a colour literal outside `tokens.css` fails the build

**Date:** 2026-09-23

**Status:** Accepted. P8.1 task 4. Retires the Geist import ADR-0069 left in place on purpose.

**Dependency (runtime, bundled into the build output).**

- `@fontsource-variable/inter` — ships Inter's `woff2` files inside the package and references
  them by relative URL, so Next bundles them and nothing resolves at runtime; §3 forbids the
  build-time download `next/font/google` performs.

**`frontend/src/styles/tokens.css` is the only file that may contain a colour literal.**
`backend/tests/unit/test_frontend_offline.py` enforces it: any hex or functional colour notation in
any other source file fails. Tailwind's default colour scale is cleared in `globals.css`
(`--color-*: initial`) and rebuilt only from the `--sg-*` properties, so `bg-red-500` is not a
class that exists. Without that, "colour means state" (§15.4) would rest on review, and a
Tailwind utility is exactly how a second red would arrive.

**Two places the plan's test was strengthened, both found by asking what it would fail on.**

1. *The plan's test passed against the violation it was written for.* It scanned for hostnames,
   and the scaffold's Geist import never spells one out — `next/font/google` is a module
   specifier that downloads at build time. The specifier is now on the forbidden list, and the
   first run failed naming `layout.tsx`. The scan is a plain substring match, so a comment that
   names the specifier trips it too; the comment was reworded rather than the match narrowed.
2. *Its colour test did not test its own docstring.* It checked that the four state names were
   declared, not that colour literals lived nowhere else. That check was added, `--sg-state-unknown`
   joined the declared names, and the first run failed on the scaffold's `globals.css` and
   `page.tsx`, both of which minted their own colours. The scaffold's marketing page was replaced
   with a placeholder that P8.2's Command Centre supersedes.

Both gates were then proved on injected violations — a Google Fonts URL in `tokens.css`, a hex
literal in `globals.css` — each failing with the file named, and passing again once removed. The
production build was checked for `googleapis`/`gstatic` references and has none; the Inter files
land in `.next/static/media`.

## ADR-0072 — null renders as "never assessed", enforced by one component and its tests

**Date:** 2026-09-24

**Status:** Accepted. P8.1 task 5.

**Dependencies (devDependencies, test-time only; none reaches the build output).**

- `vitest` — the frontend's unit test runner; shares Vite's transform, so TSX and the `@/` alias
  need no second toolchain.
- `@vitejs/plugin-react` — lets Vitest compile JSX with React 19's automatic runtime.
- `jsdom` — the DOM the component tests render into; CPU-only and offline, per §3.
- `@testing-library/react` — renders components and queries them by role and text, which is how
  the null rule's accessibility half (`role="status"`, `data-assessed`) is asserted.
- `@testing-library/jest-dom` — the `toBeInTheDocument` / `toHaveAttribute` matchers those
  assertions are written in.

**The rule, made structural.** `frontend/src/components/state/Figure.tsx` is the one place a
figure is formatted. `Figure` renders `null` as "never assessed" and `0` as `0`, because zero is a
measurement and null is the absence of one (ADR-0060). `StateDot` pairs every state colour with its
text label, and draws an unassessed station hollow as well as grey, so neither colour alone nor a
monochrome projector can make "never assessed" read as "normal" (§15.4).

**The gate.** `make frontend-lint` now runs `npm test` after `npm run lint`, so the six tests are
part of `make ci`. They were watched failing (module not found) before the component existed.

## ADR-0073 — the live spine: one buffer, one store, one socket, and a mirror test for the envelope

**Date:** 2026-09-24

**Status:** Accepted. P8.1 task 6.

**Dependency (runtime).**

- `zustand` — the one client store the socket writes into (spec §6); a hook-based store with no
  provider, so a frame can be ingested outside React and read by any component.

**What landed.** `frontend/src/lib/live/buffer.ts` caps each stream and drops the oldest, as the
backend's subscription queues do. `store.ts` holds verdicts, alerts, connection state and a count of
sequence gaps — a gap is surfaced, never smoothed (§15.3). `socket.ts` owns the one connection and
its backoff. 15 Vitest tests cover the three.

**Two places the plan was changed, both found by a test that failed first.**

1. *The plan's buffer would have frozen every chart.* It appended in place, and the store hands
   `items()` straight to subscribers, so after every frame the store held the *same array object*.
   Zustand selectors compare by identity, so a component selecting `verdicts` would never
   re-render. A store test asserting a new array per frame failed against the plan's buffer,
   verbatim, before the buffer was changed to replace its array on push. At a cap of 500 the copy
   is negligible beside the render it enables.
2. *The plan left the socket untested.* Five tests now drive it through a fake `WebSocket` and fake
   timers: frames arrive parsed, a malformed frame does not close a working connection, reconnects
   back off, an open resets the backoff, and teardown stops the retrying. The consumer call was
   also moved out of the `try`, so an exception in the store is not misreported as a bad frame.

**The envelope is hand-written, and a test stands in for the generator.** ADR-0070 generates every
API type from `contracts/openapi.json`, but OpenAPI has no vocabulary for a WebSocket message, so
`LiveFrame` cannot be generated. `backend/tests/unit/test_live_frame_mirror.py` reads the backend's
`app.schemas.live.LiveFrame` and the TypeScript declaration and fails when their field names or
frame kinds differ. It was proved on an injected drift — `heartbeat` removed from the TypeScript
kinds — which failed, and passed once restored.

## ADR-0074 — reads and the socket share one cache, and only alerts are patched live

**Date:** 2026-09-24

**Status:** Accepted. P8.1 task 7.

**Dependency (runtime).**

- `@tanstack/react-query` — the read cache every page queries (spec §6); the socket writes into
  the same entries with `setQueryData`, so a page never branches on fetched-versus-streamed.

**What landed.** `lib/api/queries.ts` holds the read keys and hooks (`useStations`, `useAlerts`).
`lib/live/patch.ts` applies an alert frame to the cached alert list: a new id is prepended and the
total rises; a known id — a closure, per ADR-0062 — is replaced in place, so it is not mistaken for
a new alert. An empty cache is left empty, because a list built only from frames would look
complete and not be. `app/providers.tsx` opens the one socket and routes each frame to both the
live store and the cache. Four Vitest tests, watched failing first.

**Two departures from the plan.**

1. The plan re-declared `StationList` and `AlertList` by hand in `queries.ts`. Both are in the
   generated contract, so they are aliased from it; ADR-0070's rule has no exception for types
   that merely happen to match today.
2. The plan held the query client in a `useRef` alongside `useState`. A client created once by
   `useState` already has a stable identity, so the ref was dropped and the client is an ordinary
   effect dependency.

**What this does not do, stated so it is not assumed.**

- *Station rows are not patched from verdict frames.* A row's `status`, `health` and `trust` are
  computed by the backend over many verdicts (ADR-0060, ADR-0041, ADR-0047). Re-deriving them in
  the browser from one verdict would be a second implementation of that logic, free to disagree
  with the first. How the station grid refreshes — a narrow refetch on verdict frames, throttled,
  or a station frame kind on the socket (a contract move) — is decided in P8.2 with the grid.
- *An alert raised during the first fetch can be missed until the next refetch.* A frame that
  arrives while the cache is still empty is dropped by design, and the fetch may already have read
  the database before that alert was written. The store's alert buffer still holds it; reconciling
  the two on fetch completion belongs with the page that renders the list.

## ADR-0075 — the frontend image builds, the profile gate comes out, and the stack starts

**Date:** 2026-09-24

**Status:** Accepted. P8.1 task 8. Closes the WSL entry in `docs/BLOCKERS.md`.

**The self-removing gate fired, and had been firing since the scaffold.** `frontend/package.json`
landed at P8.1 task 2, and from that commit `test_compose_topology.py`'s profile check was red by
design — it asserts the frontend is profile-gated *exactly* while it has no application. It was
first seen at task 7, because the full Python suite takes over twenty minutes and had not been run
in between. That is a cadence finding, not a test defect: the test did its job the moment it ran.

**What changed.**

- `frontend/.dockerignore` is new, and the build depends on it. Without it `COPY . .` would carry
  the host's `node_modules` into the builder stage, over the Linux tree `npm ci` just installed —
  and on a Windows host that tree holds Windows-native binaries (Next's SWC, Tailwind's oxide,
  lightningcss) that cannot run in the image. `.next` and local build caches are excluded for the
  same reason.
- The frontend service's `profiles:` key is removed from `docker-compose.yml`, so
  `docker compose up --build` — §17.2 P9's literal command — starts the whole system.
- The guard in `make docker-build` that enforced that removal is deleted, as its own message said
  to do.
- The Dockerfile's "not yet exercised" header is replaced by the two preconditions it still
  depends on, which `test_frontend_preconditions.py` asserts.

**Evidence.** The image built on the first attempt; the plan expected failures there and there
were none, because tasks 2 and 3 had already satisfied both preconditions under test.
`make docker-build` exited 0, building both images. Beyond the plan, the stack was started with
`docker compose up --wait`: `db`, `backend` and `frontend` all reached healthy, the frontend
answered HTTP 200, and the backend ran all three Alembic migrations against PostgreSQL — the first
time that branch has executed anywhere. It shows the schema creates on PostgreSQL; it does not yet
exercise the append-only triggers' *behaviour* there, which remains STATE's open item.

## ADR-0076 — the API admits the console's origin, and only that

**Date:** 2026-09-24

**Status:** Accepted. P8.2 task 1.

**The gap.** The backend had no CORS policy. Every API test passed, because no test is a browser,
but the console is served from `:3000` and reads `:8000` — a different origin — so the browser
would have refused every `fetch` the Command Centre made. It was found by reading `main.py` while
planning P8.2, not by a failure; it would have surfaced as a blank grid the first time the page
ran against a real backend.

**The policy.** `CORSMiddleware` with `settings.cors_origins` (default `http://localhost:3000` and
`http://127.0.0.1:3000`, overridable as a JSON list in `SKYGUARD_CORS_ORIGINS`), methods `GET` and
`POST`, header `Content-Type`. **No wildcard and no credentials**: there is no authentication in
this system (§3), so there are no cookies to share, and a wildcard would let any page a judge's
laptop opened read the station network. The WebSocket is not subject to CORS; it is unchanged.

**Evidence.** `test_cors.py` asserts the header for the console on `/health` and on a contract
route, its absence for an unlisted origin, and the absence of `allow-credentials`; the two
console-origin cases failed before the middleware existed. The contract is unchanged
(`make contract-verify` exit 0) and the API suite passes in full.

## ADR-0077 — station rows follow the stream by throttled refetch

**Date:** 2026-09-24

**Status:** Accepted. P8.2 task 3. Settles the question ADR-0074 left open.

**Decision.** A `verdict` frame schedules a refetch of the station list; it is never used to
compute the row. `lib/live/refresh.ts` throttles those refetches to one per `STATION_REFRESH_MS`
(1000 ms, a chosen pace) with a leading and a trailing edge: the first verdict of a burst is
reflected at once, the last is never left unreflected, and fifty verdicts in a second cost two
requests, not fifty.

**Rejected alternatives.**

- *Deriving the row in the browser from one verdict.* Status, health and trust are computed by
  the backend over many verdicts (ADR-0041, ADR-0047, ADR-0060); a second implementation in
  TypeScript would be free to disagree with the first, and the console would then show a number
  no endpoint returns.
- *A `station` frame kind on the socket.* It would make rows exact and push-driven, but it is a
  contract move — `LiveFrame` gains a kind and the mirror test (ADR-0073) with it — and nine rows
  refreshed once a second do not need it. It stays available if the grid ever grows.

**Evidence.** Four Vitest tests with fake timers: a burst gives exactly one leading and one
trailing refetch of `["stations"]`; a lone verdict gives one; heartbeats and alerts give none;
`dispose` cancels the pending trailing call. Watched failing first. The refresher is created and
disposed inside the provider's socket effect.

## ADR-0078 — the map is computed locally, and ships without a national outline for now

**Date:** 2026-09-24

**Status:** Accepted. P8.2 tasks 4 and 5.

**Dependency (runtime).**

- `d3-delaunay` — the Voronoi tessellation behind the station catchment cells (spec §3); a
  small, dependency-light module, and the cells are otherwise a computational-geometry routine
  this project has no reason to own. `@types/d3-delaunay` (dev) types it.
- `motion` — Framer Motion under its current package name; the spring physics the spec's motion
  rules are written in (§4: stiffness 170, damping 26), with `useReducedMotion` for the
  reduced-motion path.

**The map component** (`components/map/NetworkMap.tsx`) pans by drag and zooms by wheel or by
three buttons, on springs, directly under reduced motion. The proximity reveal is a second,
brighter copy of the dot grid masked by one circle at the cursor: brightness only, never hue, and
only the mask moves per frame. Markers are links named with the station and its state, and an
unassessed station is a hollow grey dot whose cell stays untinted. A critical station's emphasis
is an expanding ring that thins as it grows — weight and scale, not light.

**The projection** is equirectangular with longitude compressed by cos(22°), written in
`lib/map/geometry.ts` rather than taken from `d3-geo`: nine points and a dot grid inside one
country do not need a general projection library, and a test pins the property that matters —
a degree of longitude is cos(22°) of a degree of latitude, so India is not stretched sideways.

**The national outline is deferred, by the human's decision (2026-09-24).** P8.1 task 1 required
an officially-approved boundary. The Survey of India's Online Maps Portal is the only official
source (its 1:1M administrative boundary database), and it was not working when the human tried
it; the other downloads found (GitHub collections, HDX/geoBoundaries, India Geodata) are community
datasets that the plan's own test refuses by name. The human then ruled that the boundary is not
worth blocking on. **So the map draws no border at all** — graticule, catchment cells and
stations — and says in a caption that the outline awaits an approved source. Drawing a community
outline would have been the one choice that could be wrong in a way that matters for a Government
of India programme; drawing none cannot be. The outline arrives later as one optional layer, and
P8.1 task 1's checksum gate still applies to it when it does.

## ADR-0079 — the Playwright smoke runs against a live backend, and P7's gate is discharged

**Date:** 2026-09-24

**Status:** Accepted. P8.2 task 8. Closes the obligation P7 transferred to P8 (2026-09-21).

**Dependency (devDependency, test-time only).**

- `@playwright/test` — the browser runner §17.2's P7 row names for the smoke; its Chromium is a
  dev-time download (`npx playwright install chromium`) and never part of the demo path.

**What runs.** `make frontend-smoke` builds the frontend and runs `npx playwright test`.
Playwright's `webServer` starts both halves itself: `scripts/smoke_stack.py` — a fresh SQLite file
in a temporary directory, `alembic upgrade head`, the station seed, and uvicorn on `:8000` with the
stream simulator replaying AWS-001 every 0.3 s and the trained bundle loaded — and `next start` on
`:3000`. It never touches the developer's own `skyguard.db`. The spec asserts nine station rows,
the socket reading "Live", AWS-001 leaving "never assessed" once the real pipeline scores it, and
AWS-008 still "never assessed" because nothing streams it.

**Proved able to fail.** With `SMOKE_WITHOUT_BACKEND=1` Playwright starts only the frontend; the
page reports the backend unreachable, the row assertion fails (expected 9, received 0), exit 1.

**Why it is not a `ci` prerequisite.** It needs Chromium and free ports 3000 and 8000, which
`make ci` does not otherwise assume. It is a named, runnable gate beside `ci`, as the benchmark
targets are.

**Two things found by running the page against the live stack**, neither visible to a unit test:

1. *The backend had no CORS policy* (ADR-0076) — found while planning, fixed first.
2. *Two station labels collided*: Bangalore and Madras sit at one latitude 2.5° apart, so
   AWS-005's handle ran into AWS-003's dot. A label now moves left when a neighbour occupies the
   space on its right; a test pins that pair.

**Known and accepted.** Next warns that `next start` does not match `output: "standalone"`; it
serves the build correctly, and the container uses the standalone server as the Dockerfile says.
Next's link prefetch requests `/stations/{id}`, which 404s until P8.3 builds Station Detail.

## ADR-0080 — the four remaining pages, P8's gate, and what the live stack showed

**Date:** 2026-09-24

**Status:** Accepted. P8.3 (`docs/plans/2026-09-24-p8-3-pages-and-gate.md`), tasks 1–7.

**What landed.** Station Detail (the T/P/RH card stack, observed against expected, the anomaly
score, the twin profile, anomaly history, the network comparison), Alert Investigation (narrative,
confidence, channel contributions, evidence, the guard, raw against corrected, the three
decisions), Sensor Health (every sensor riskiest first, drift with its interval, time to threshold
under linear continuation, never a date) and FaultLab (the INJECT control and a live latency
readout). Charts are hand-written SVG (`lib/charts/path.ts`): a missing reading breaks the line and
is never drawn at zero or bridged. One shared header; every read and write surfaces the backend's
refusal in its own words (`client.ts` now reads FastAPI's `detail`).

**P8's §17.2 gate is met.** `npm run build` exits 0, and `make frontend-smoke` exits 0 over two
specs: the Command Centre against a live stream, and **inject → alert → XAI** through FaultLab,
ending with a human decision recorded. Each spec was proved able to fail with the backend left out.

**Four things the live stack showed that no unit test could** (full evidence in
`docs/BLOCKERS.md`, 2026-09-24):

1. *`/models/status` reported no temporal model while one was serving.* `_has_temporal` read a
   `name` attribute no channel has; the test's stub declared that attribute and so agreed with the
   bug. **Fixed**: the route reads the `Channel` protocol's `channel` property, and the test uses a
   real, unfitted `TemporalChannel`.
2. *Alerts can carry severity NORMAL.* An injected frozen fault raised an alert labelled `normal`
   whose own narrative places it in the Watch band. FaultLab therefore measures latency **to the
   alert**, the system's decision, not to a severity label — a readout keyed on severity would
   have waited for ever. The backend inconsistency itself is open.
3. *Live detection misses faults the benchmark catches.* A gross calibration offset raised nothing
   in ~100 faulted readings although the P5 ablation caught every event of that type (`results.learned.full.event.by_fault_type.CALIBRATION_OFFSET` in `benchmarks/results/20260914T145104Z-ablation.json`);
   a gross spike scored far below the operating point, consistent with the benchmark's
   minority detection of spikes (`results.learned.full.event.by_fault_type.SPIKE` in `benchmarks/results/20260914T145104Z-ablation.json`). **Nothing in the
   model, fusion or operating point was changed** — tuning a threshold until the demo fires is what
   §1.1 forbids. The gate spec injects a gross frozen value, which the live path does catch, and
   says why in its header.
4. *Attribution and the ack's start are off.* The frozen-humidity alert blamed another variable,
   and the ack's `starts_at` precedes the first faulted reading by one. Both open, in BLOCKERS.

## ADR-0081 — the accessibility review of the state palette and the five pages

**Date:** 2026-09-24

**Status:** Accepted. §22's `design:accessibility-review` for P8, run against WCAG 2.1 AA.

**Method.** Contrast was computed for every token pair the pages actually use (WCAG relative
luminance), and the four state inks were passed through the Machado 2009 protanopia,
deuteranopia and tritanopia matrices and compared in CIELAB. Keyboard and screen-reader
behaviour was read from the components and their tests.

**Passes.** Body text, muted text on the canvas and on panels, every state ink as text or mark,
and text on the INJECT button all clear 4.5:1 <!-- threshold: WCAG 1.4.3 --> on the surfaces they
sit on. The unassessed grey is below 3:1 <!-- threshold: WCAG 1.4.11 --> on its own, but it never
appears alone: every unassessed mark carries a `rule-strong` outline that clears it, and a text
label. Every state is carried by a text label beside its colour (`StateDot`, the count tiles, the
grid, the alert stream) and by an accessible name on each map marker. Landmarks (header, nav,
main), `lang`, focus-visible rings on every control, the variable stack's arrow keys, the cold
open's key-to-skip, `role="status"` on the stream state and `role="alert"` on refusals are in
place, and every form field has a label.

**Three fixes, made here.**

1. *Muted text on the control grey fell below 4.5:1* — FaultLab's placeholder and the hover
   state of grid and alert rows. Those surfaces now use the canvas value, where muted text passes.
2. *On the map, watch and suspicious differed by colour alone*, and under deuteranopia those two
   inks come closest of any pair. Watch now draws a dashed ring, suspicious a solid one, critical
   a solid one that also pulses; a test pins the dash.
3. *SVG links draw their focus ring unreliably*, so map markers get an explicit
   `:focus-visible` outline in the accent.

**Accepted as is.** The map's zoom buttons are smaller than 44 px (that is AAA, 2.5.5; AA's 2.5.8
in WCAG 2.2 asks less). New alerts are not announced by a live region, deliberately: at stream
pace it would talk over the operator; the stream state is announced instead. Charts carry a name
but no data table; each sits beside the figures it plots. A screen-reader pass with NVDA or
VoiceOver was not run and should be before the demo.

## ADR-0082 — P8's phase-end code review: four findings, all fixed before the tag

**Date:** 2026-09-24

**Status:** Accepted. §22's phase-end review over `phase-7-green..HEAD`, medium depth. The backend
changes (CORS, the `/models/status` fix) were found correct; four findings were in the frontend
and its compose wiring, and each was fixed with a test that failed first.

1. *"Retrying" was a false statement.* The station and alert lists gave up after React Query's
   retries, and the socket cannot refill an empty alert cache, so a console opened while the
   backend was down never recovered. Both lists now reconcile every `LIST_RECONCILE_MS`; a test
   takes the backend down and back up and watches the panel recover.
2. *The browser's API URL was set where it does nothing.* Next inlines `NEXT_PUBLIC_*` at
   `npm run build`, so the compose runtime variable was ignored and a non-default `BACKEND_PORT`
   broke every read. It is now a build argument declared in the Dockerfile's builder stage, and
   the backend's CORS origins follow `FRONTEND_PORT`. `test_compose_topology.py` pins both.
3. *A map click reloaded the page*, dropping the live store, the socket and the cache, and
   replaying the cold open. Markers are now Next `Link`s; the Command Centre smoke marks `window`,
   clicks a marker and asserts the mark survived. Running that spec found a second defect: the
   station label had `pointer-events: none`, so clicking the name fell through to the catchment
   cell. The label is now part of the target and the decorative layers are inert.
4. *An alert frame could be lost* if it landed while a fetch was in flight. The periodic
   reconcile in (1) bounds the loss to one interval.

## ADR-0083 — P9.0: live detection reconciled with the benchmark, and what the benchmark cannot say about offsets

**Date:** 2026-09-25

**Status:** Accepted. Opens P9. The human chose to investigate `docs/BLOCKERS.md`'s 2026-09-24
entry before the sealed run (2026-09-25), because the one sealed run should measure the final
engine. Every fix below has a test that failed first; nothing in the model, the fusion, the
operating point or the guard was changed.

**Method.** One faulted series was scored two ways — whole, as the benchmark scores, and one
169-hour window at a time, as ingest scores — and compared row by row. Where they diverged, the
feature frames were diffed column by column.

1. *Serving was a different detector from the one measured (findings 1 and 2).* The climatology
   z is an expanding per-(month, hour) reference with a floor of `MINIMUM_CLIMATOLOGY_SAMPLES`
   prior readings; a 169-hour window holds fewer per cell than the floor, so every climatology z
   in it was null. Isolation went silent, persistence's CUSUM had nothing to accumulate, and
   Statistical lost a view. Scoring each row with its full prior history reproduced batch exactly,
   which located the whole divergence in that one family. **Decision (human, 2026-09-25): seed
   from the bundle.** `ModelBundle.histories` carries each station's clean record;
   `build_features(history=)` reduces only the rows **strictly before** the window to a
   `ClimatologyPrior` and continues the expanding sums from it. The strictly-before rule lives in
   the feature library, not in callers, because the demo replays the last year of that same
   record and a reading inside its own reference is the leakage `add_climatology_z` was written
   to prevent. Raw rows rather than precomputed totals, for the same reason. `detect` refuses a
   bundle with no history for the station. A live window now scores identically to whole-record
   scoring (`test_a_live_window_scores_as_the_full_record_when_the_bundle_carries_history`).
   Loading full history per reading instead was measured and rejected as too slow for the stream.
2. *A flagged verdict could read NORMAL (finding 3).* The operating point is chosen on `val` and
   sits inside §11.1's NORMAL band. **Decision (human, 2026-09-25): the flag floors severity at
   WATCH.** `common.severity_for(score, flagged=)` is the one definition; it only raises, and only
   flagged rows. `Anomaly.flagged` is a **new required contract field** — the payload could not
   otherwise say the detector flagged a row, and the validator could not check the floor. This is
   a breaking move: `contracts/openapi.json`, the generated client and §15.1's worked example are
   updated together.
3. *FaultLab's acknowledged start was one reading early (finding 4).* `step` advanced its cursor
   after awaiting ingest, so an injection landing in the await claimed the in-flight reading. The
   cursor is now claimed before the await.
4. *A gross humidity fault could not reach the detector (found here).* `ObservationIn` bounded
   humidity to its physical range while temperature and pressure were never bounded at the API,
   so a hygrometer reading above saturation was a 422 and FaultLab's gross humidity offset killed
   the stream simulator. The benchmark suites contain such readings and the detector was measured
   on them. The bound is removed (a loosening: no previously valid client becomes invalid); Layer
   0 flags the value ERRONEOUS, and `parts.derive` returns null dew point and vapour pressure
   outside the physics module's domain rather than raising.
5. *A stuck hygrometer was blamed on a working sensor (finding 3, second half).* §12.2's table
   and residual route read one-step changes, so they name whatever moved; a hygrometer stuck while
   the air warms produces the table's own "temperature sensor" row. This is ADR-0024's blindness
   in a new place, and ADR-0040 never measured attribution by fault type. When §12.1's tree says
   FROZEN or MISSING, `attribute` now names the variable held longest (repeated value, or
   absence) and nobody on a tie; every other cause keeps the table.

**What the reconciled pipeline shows on the demo station** (scratch diagnostics, not a
benchmark; no number here is a result). A gross spike is caught at onset and attributed to
temperature — §15.1's worked example is consistent with the detector again. A frozen hygrometer
is caught within a day and attributed to humidity. A gross humidity offset is scored and flagged.
**An isolated gross temperature or pressure calibration offset is mostly not flagged at all.**

6. *Why the benchmark says every offset is detected — an open question for P9, not a fix.* The
   ablation's event metric reports every CALIBRATION_OFFSET event detected. Replaying `val`
   through the shipped detector shows why: `faultlab/scenarios.py` places every permanent fault in
   the series **tail** so its rows fit the base-rate budget, so each station's offsets are packed
   into the final weeks and **stack**, every offset's window ends at the same final instant, and
   each is credited with flags raised in a tail that carries several simultaneous offsets and
   other faults. The event metric is honest about what it counts; what it cannot say is whether
   an **isolated** offset — the realistic case, and what FaultLab injects live — is detected. The
   sealed `test` suite was built by the same rule. Deciding how P9 reports offsets must be done
   before the suite is opened; it is recorded as P9's first open decision in `docs/STATE.md`.

**Carried, not fixed:** `test_main.py::test_liveness_and_readiness_answer_differently` reads
`app.state.runtime` without running the lifespan and passes only when an earlier test in the
same process has left it set (it fails under `pytest backend/tests/unit` alone, and passes in
`make ci`'s full run). `scripts/train_bundle.py` was over §8's 400-line ceiling before this work.
Both are listed as P9 tasks.

## ADR-0084 — pre-registered: detection of an isolated calibration offset

**Date:** 2026-09-25

**Status:** Accepted, and **pre-registered**: written and committed before the benchmark it
describes exists, as ADR-0030 and ADR-0043 were. Nothing below may be changed after the first
run except by a new ADR that says why.

**Context.** ADR-0083 §6: the sealed suites place every permanent fault in the series tail, where
the offsets stack and share one end instant, so the event metric credits each offset with flags
raised on the stack. It cannot say whether an **isolated** offset — the realistic case, and what
FaultLab injects live — is detected, and scratch diagnostics on the demo station suggest most
are not. **Decision (human, 2026-09-25):** keep the sealed event metric, untouched and reported
with that caveat, and add this second measure beside it, built only from unsealed data.

**Protocol.**

1. **What is scored:** the shipped system — `models/current`, through `services.inference.detect`,
   at the bundle's own operating point, with the station history that serving uses. No channel,
   fusion, guard or threshold is refitted or tuned for this measure, and none may be tuned in
   response to it before the sealed run.
2. **Series:** each station's clean record in `data/raw/`, one private copy per scenario, so no two
   faults ever share a series. The channels were fitted on this same record; the sealed suites are
   built on it too, so this measure carries the same exposure and is no more flattering in that
   respect than they are.
3. **Scenarios:** every station × {temperature, pressure, humidity} × §9.1's four severity bands ×
   `ONSETS_PER_CELL` onsets. The offset is §9.1's own injector at the band's magnitude, sized by the
   bundle's frozen `sigma_r` — exactly what FaultLab injects live.
4. **Onsets:** drawn from a fixed seed, uniformly over rows that have at least
   `MINIMUM_HISTORY_HOURS` of record before them (so every (month, hour) climatology cell is
   populated) and `HORIZON_HOURS` after.
   <!-- threshold: one year of history, one week of horizon, three onsets per cell -- inputs chosen before any run -->
5. **Detection:** an offset is detected if any reading in `[onset, onset + HORIZON_HOURS)` is
   flagged. A fixed horizon is what removes the stacked-tail artefact: every event gets the same
   number of chances, whenever it starts.
6. **Chance:** the same windows are scored on the **unfaulted** copy, and the fraction flagged is
   reported beside every detection rate. A detection rate means nothing without it: a week is long
   enough for background flags to "detect" an offset that the detector never saw.
7. **Reported:** detection rate and chance rate per variable × band and pooled per band, the event
   counts behind each, and the median hours from onset to first flag among detected events — in
   `benchmarks/results/<timestamp>-isolated_offsets.json` with the standard provenance header, and
   in `BENCHMARKS.md` next to the sealed event metric. No single headline number (§14.2).

## ADR-0085 — findings: the shipped system does not see an isolated temperature or pressure offset

**Date:** 2026-09-25

**Status:** Accepted. The first run of ADR-0084's pre-registered protocol,
`benchmarks/results/20260924T232250Z-isolated_offsets.json` (`make bench-offsets`, exit 0). Every
figure lives in that file; this entry states only what the figures say, in words, per §14.6.
Nothing was tuned in response, and ADR-0084 §1 forbids tuning before the sealed run.

1. **Humidity offsets are detected.** From the moderate band up, detection sits well clear of the
   chance rate in the same windows, and even the mild band clears chance.
2. **Pressure offsets are not detected at all.** In every band the detection rate equals the chance
   rate: the flags inside the horizon are the ones the unfaulted series raises anyway.
3. **Temperature offsets are barely detected.** Only the gross band clears chance, and not by
   much; the other three bands sit at or below it.
4. **So the sealed event metric's clean sweep of offsets describes the stacked tail, not the
   detector** (ADR-0083 §6). §9.1 calls the calibration offset the most common real AWS failure and
   the hardest to catch; on temperature and pressure, when it arrives alone, the shipped system
   does not catch it.

**Why, as far as the channels explain it** (not measured here, a reading of the design): an
offset preserves the diurnal shape, each variable's own dynamics and — for pressure, which Channel
D's thermodynamic table never reads (ADR-0040) — any coherence test. Channel E's whitened CUSUM
sees the onset of a step far more readily than its persistence, by its own docstring
(`cusum.whitened_cusum`), and the expanding climatology absorbs a permanent step over time.
Humidity is caught because a humidity offset moves vapour pressure against temperature, which is
exactly what Channel D exists to see.

**What follows.** The P9 report carries both measures side by side (ADR-0084 §7). Whether to
improve offset detection before the sealed run — a model change, which would re-open P5-level
work and require re-running the unsealed benchmarks — is a human decision, recorded as open in
`docs/STATE.md`. The §19 demo leads with a frozen sensor, as decided on 2026-09-25, and should not
show a temperature or pressure offset as a catch.

## ADR-0086 — packaging: the measured bundle is committed, and the demo is offline at run time

**Date:** 2026-09-25

**Status:** Accepted (human decision, 2026-09-25). Supersedes, in part, ADR-0049's rule that the
bundle is never committed. Settles STATE open item 17.

**Context.** §17.2's P9 gate is `docker compose up --build` on a clean clone, followed by passing
health checks, and CLAUDE.md requires the demo to run with no internet. A clean clone has neither
`data/raw/` nor `models/` (both gitignored), and serving needs the fitted bundle. The bundle is
one pickle of roughly 65 MB plus a small manifest. Three ways to ship it were weighed:

1. **Git LFS.** Rejected. A clone made without git-lfs installed receives a pointer file where the
   pickle should be, and the service fails confusingly rather than refusing clearly. GitHub's free
   LFS bandwidth is exhausted after a small number of clones, which is exactly the judging
   pattern.
2. **Commit the bundle plainly.** Chosen.
3. **Vendor `data/raw/` and build the bundle with `make faultlab train` before `compose up`.**
   Rejected. It puts minutes of CPU training on a judge's laptop, and — the deciding point — the
   model served would be a refit, not the model the benchmarks measured.

**Decision.**

1. **The bundle is committed once, from the P9 single run** (`make bench-all`, which retrains
   before it benchmarks). The served model is then byte-for-byte the one `docs/BENCHMARKS.md`
   describes; its manifest `version` is the join key, and the commit that adds it names the
   `git_sha` of that run. Every later retrain adds its full size to history permanently, so a
   retrain is committed only with an ADR entry saying why.
2. **The exception is narrow.** `.gitignore` keeps ignoring `models/` except
   `models/current/bundle.pickle` and `models/current/manifest.json`. The
   `check-added-large-files` hook keeps its limit and excludes that one path; it is not raised for
   the repository, and `--no-verify` remains forbidden. The pickle is above GitHub's per-file
   warning size and well under its hard limit. The warning is accepted rather than adding a
   compression layer to the loader and the trainer: git already zlib-compresses every object, so
   the clone pays the compressed size either way (about a third of the file), and only the
   warning would change. If a retrain ever approaches the hard limit, compression is the answer.
3. **ADR-0049's objection to committing a pickle is answered, not ignored.** "Loadable only by
   the library versions that wrote it" is already enforced: `registry.load_bundle` refuses a
   bundle whose recorded environment differs from the running one (`StaleBundleError`), and the
   image installs from `uv.lock`, so drift fails loudly at startup rather than serving a different
   model. "Opaque" remains true; the manifest and the benchmark `git_sha` are the audit trail.
4. **The image carries everything serving reads.** The backend image copies the bundle,
   `data/demo/` and `benchmarks/scenarios/scenarios.yaml` (FaultLab's listing reads only that
   committed file, never the gitignored suite Parquet), and compose points `SKYGUARD_MODEL_DIR`
   and the simulator source at them by absolute path. Baked into the image rather than
   bind-mounted, so the container does not depend on host paths.
5. **"No network" means at run time.** `docker compose up --build` must pull base images and
   install locked packages, so the build needs the network; making the build offline too would
   mean vendoring wheels, `node_modules` and saved images for no demo benefit. Once built, nothing
   may reach the internet.
6. **Run-time offline is proven, not asserted.** The clean-clone gate brings the stack up with
   its containers on an internal-only network, then requires `/health`, readiness and a frontend
   page to answer; and the built frontend is scanned for external origins (fonts, tiles, CDN
   scripts), which would pass on a connected laptop and fail in the demo hall.

**Consequences.** A clone grows by the bundle's compressed size. The committed bundle is
`skyguard-482d1f57cf22`, written by `make bench-all` at `929cf7c` — the run `BENCHMARKS.md`
reports — and the same version as the bundle before it, the retrain being deterministic. The judge path is: clone, `docker compose up
--build`, open the console. `make train` still works and still writes `models/current`; running it
produces a working-tree change to a tracked file, which is the intended signal that the served
model no longer matches the measured one.

## ADR-0087 — India's outline is vendored from Natural Earth's India point-of-view edition

**Date:** 2026-09-26

**Status:** Accepted. **Supersedes ADR-0078's deferral** of the national outline, and P8.1 task 1's
rule that only an officially approved source (Survey of India, `data.gov.in`) may supply it.
**Human decision (2026-09-26):** any commercially available Indian political boundary map may be
used.

**The source.** Natural Earth's Admin-0 countries at 1:10m, **India point-of-view edition**
(`ne_10m_admin_0_countries_ind`), from the project's own repository. Natural Earth is public
domain, so commercial use and redistribution are unrestricted. The point-of-view edition is the
deciding detail, not the publisher: Natural Earth draws disputed boundaries once per viewpoint,
and this edition draws them as the Government of India depicts them. Its default edition does not
— checked on 2026-09-26, it leaves Aksai Chin, Gilgit and Muzaffarabad outside India. For a
Government of India programme the relaxed rule widens *who may publish* the outline, never *what
it may show*; a commercially available map with the wrong depiction would still be wrong.

**The gate** is P8.1's design, kept, with its source test replaced by a depiction test.
`data/GEO_MANIFEST.json` records the source URL and its checksum, the licence, the retrieval
time, the vendored file's checksum and its bounds; `test_geo_manifest.py` asserts the checksum
(proven to fail on a one-byte change), the India point-of-view source, the extent, and **the
depiction by place**: Aksai Chin, Gilgit, Muzaffarabad, Tawang, New Delhi, Port Blair and Kavaratti
inside; Lahore, Kathmandu, Dhaka and Colombo outside. Run against the default edition, that test
fails on exactly the three places the default edition moves.

**The file** is GeoJSON at `frontend/src/lib/map/india.geo.json`, not P8.1's TopoJSON under
`data/geo/`: the frontend image builds from `frontend/` alone, so the file must live inside it, and
GeoJSON needs no decoding library, so no dependency is added. `scripts/vendor_india_boundary.py`
produces it from the downloaded source: India's feature, unchanged except for coordinates rounded
to three decimal places (about 110 m, finer than the 1:10m source and than any zoom the map
allows) and the consecutive duplicate points that rounding creates. No ring was lost.

**The map** draws a faint land tint, clips the catchment cells to the outline (they previously ran
into the sea and across borders), and strokes a hairline boundary above them; the caption credits
the source. It remains the only border drawn: no state boundaries.

**Consequences.** The README's limitation about the missing outline is removed. The outline is
committed and fetched from nowhere at run time, so ADR-0086's offline property is unchanged.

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

## ADR-0089 — findings: Channel F sees isolated pressure offsets, and does not ship

**Date:** 2026-09-26

**Status:** Accepted. The pre-registered run of ADR-0088, `make bench-all` at `80c81a1` (exit 0),
decided by `app.eval.preregistered.era5_decision`. Every figure lives in
`benchmarks/results/era5-trial/` — the ten results files of that run and
`*-era5_decision.json`; this entry states only what they say, in words, per §14.6. Nothing was
tuned in response.

1. **Criterion (a), detection — passed.** For pressure, the detection rate cleared the chance rate
   in all three required bands, weakly in the moderate band and decisively in the severe and gross
   bands, where ADR-0085 had found detection indistinguishable from chance in every band. The
   mild band stayed at chance, as ADR-0088 expected.
2. **Criterion (b), no new false alarms — failed.** The pooled chance rate — how often the same
   windows are flagged with no offset injected — rose above the first run's plus ADR-0088's fixed
   margin. The channel buys its detection partly with background flags.
3. **Where those flags come from.** Half of the windows newly flagged on the unfaulted record sit
   at AWS-005 (Bangalore) and AWS-008 (Srinagar), the two elevated stations whose station-to-ERA5
   difference carries a sea-level-reduction bias that a per-hour-of-day bias does not absorb —
   daily at Bangalore beyond its hourly median, seasonal at Srinagar (`DATASET_CARD.md`, recorded
   before the run). The remainder are spread thinly over the low-lying stations.
4. **Nothing else moved.** Every fixed-variant row of the ablation, guard and calibration results,
   and every row of channels A–E in the channel results, is identical to the first run's
   (`929cf7c`): the reference column reached no model it was not meant to (ADR-0088 §3).

**Decision, as ADR-0088 §4 fixed in advance:** Channel F does not ship. It stays in the code as a
documented, tested, **unenabled** path — `bench_channels.UNENABLED`; the learned fusions follow
the channel registry (`ENABLED_CHANNELS`), not the enum; the contract field stays and reads 0.0 —
and the served bundle and `docs/BENCHMARKS.md` remain the first run's. The trial's results live
under `benchmarks/results/era5-trial/`, outside the report's one-commit set, so the published
report is unchanged and the second opening of `test` is on record beside it.

**Found on the way, and fixed.** The committed bundle was pickled before `ModelBundle.references`
existed; unpickling does not run dataclass defaults, so serving would have crashed on the very
bundle the demo ships. `ModelBundle.__setstate__` now fills fields added after pickling (named
explicitly; never `environment`), pinned by a test that loads the committed bundle and scores.

**What would change the answer** (a new, pre-registered ADR, not a retune): a bias model that
absorbs the elevated stations' reduction error — per month as well as per hour, or regressed on
station temperature — which targets exactly the stations that produced the extra flags. The
README's first limitation stands.

## ADR-0090 — the stream simulator replays the whole network, not one station

**Date:** 2026-09-28

**Status:** Accepted. Human directive (2026-09-28): the demo is done; the live console must stop
assessing one station out of nine.

**Context.** ADR-0064 streamed one recorded station — `data/demo/AWS-001-2024.parquet` — so for the
whole of a run the Command Centre showed New Delhi assessed and the other eight stations "never
assessed", and FaultLab refused (409) to fault any station but the streamed one. That was honest
(ADR-0060: null renders as "never assessed", never a default) but it made a network trust layer
look like a single-station one, and the Playwright smoke pinned it as expected behaviour.

**Decision.**

1. **`data/demo/` holds one committed year per station**, cut by `scripts/demo_network.py`
   (`make data-demo`) as exactly the 2024 rows of that station's `data/raw/` record — the same cut
   the original file was. Regenerating reproduced `AWS-001-2024.parquet` byte-for-byte, so the new
   files replay nothing the benchmarks did not see. `data/raw/` and `data/MANIFEST.json` are
   untouched, so no dataset hash or benchmark provenance moves.
2. **`SKYGUARD_SIMULATOR_SOURCE` may name a directory.** `load_sources` reads every Parquet in it,
   one station per file, and refuses two files claiming one station. A single file is still a
   network of one, so every existing single-station caller works unchanged. Compose, the smoke
   stack and the default setting now name `data/demo`.
3. **`StreamNetwork` steps the stations in lockstep, one after another, on one loop** — never
   concurrently. SQLite has a single writer, and one shared tick keeps the map showing one moment
   rather than nine drifting clocks. Each station is still its own `StreamSimulator`: backfill,
   resume, end-of-file and injection semantics (ADR-0064, ADR-0065) are unchanged per station.
4. **One station's failure is its own.** A station whose backfill or step raises is stopped and
   logged; the rest keep streaming. A station the bundle cannot score is left out with a warning
   rather than refusing the whole network; only a network with nothing scoreable does not start.
5. **FaultLab reaches every streamed station.** `POST /faultlab/inject` looks the station up in the
   network; a station not being streamed is still a 409, naming the station. The contract's
   request and response schemas do not change. The console's station picker no longer marks one
   station "(streaming)".

**Consequences.** The Playwright smoke now asserts every station row leaves "never assessed". The
same commit replaces its stale "national outline is withheld" assertion, left red by ADR-0087,
with a check that the outline is drawn and credited. Pace is unchanged per tick, so a tick now
does a station-count multiple of the inference work — and inference, not the interval, now sets
the pace. Observed once in the compose stack on the development laptop's CPU (an operational
observation, not a benchmark): a full tick took about five times the configured interval, so
each station advanced a recorded hour roughly every ten seconds rather than every two, and an
injected fault surfaces correspondingly later. Correctness is unaffected. If the demo needs the
old pace back, the next step is to run inference off the event loop or batch a tick's stations
— a separate task, not done here.

## ADR-0091 — the FaultLab suites are committed: their bytes are canonical, not re-derivable

**Date:** 2026-09-28

**Status:** Accepted. Found while fixing CI (human directive 2026-09-28, "correct the github commit
failure"). Supersedes the reason recorded in `.gitignore` at `0a232aa` for ignoring the suites.

**Context.** The only CI run on `main` failed. The frontend job never installed its dependencies;
the Python job ran tests that read the gitignored `data/raw/` and FaultLab suites (they had been
skipped until ADR-0086 committed the bundle their guard looked for). `data/raw/` restores honestly:
a fresh Meteostat fetch, on Windows and on the Linux runner, matches `data/MANIFEST.json` exactly.
The suites do not. Rebuilt on Linux from the same `data/raw/` and seeds, the sealed `test/` suite
reproduced its committed digest and every `dev/` file matched, but `val/AWS-005.parquet` differed —
in **one** reading, by one unit in the last place. The NOISE injector draws with Python's
`random.gauss`, whose `log`, `cos` and `sin` come from the platform's C maths library; MSVC's and
glibc's differ in the last bit (reproduced directly: the same seeded `gauss` stream hashes
differently on the two platforms). §9.2's "scenario + seed gives byte-identical output" therefore
holds **per platform**, not across them — and the committed suites were built on Windows.

**Decision.**

1. **The suite Parquets are committed** (7.6 MB, the largest file well under the pre-commit
   limit). The committed bytes are canonical; nothing is regenerated, resealed or re-measured, so
   every number in `benchmarks/results/` still describes exactly these files.
2. **CI verifies, it does not rebuild.** `make faultlab-verify` runs before the tests: checksums
   against the committed manifests and the `test/` seal. CI restores `data/raw/` with the new
   `make data-restore` (fetch with the manifest written elsewhere, verify against the committed
   one), cached on the manifest's hash. The frontend job runs the new `make frontend-install`.
3. **The injector is not changed.** Replacing `random.gauss` with something bit-exact across
   platforms would change every suite's bytes, force a reseal of `test/` and stale every published
   benchmark — a large price for a last-bit difference in one reading.

**Consequences.** A Linux or macOS teammate who runs `make faultlab` will get a `val/` suite that
fails `faultlab-verify`; they should use the committed suites and not rebuild. `faultlab-verify`'s
determinism check rebuilds only each suite's first station, which happens to be unaffected, so it
passes on Linux against the committed files — by luck of which station it samples, not because the
builder is cross-platform exact. Making the injectors platform-exact is future work, only worth
doing at a moment when a reseal is being done anyway.

## ADR-0092 — the console is redesigned: palette A, glass, a hero layout, and light that means something

**Date:** 2026-09-28

**Status:** Accepted. Human decisions (2026-09-28), taken after reviewing four reference images and
one motion reference against the P8 spec. Supersedes, **for the frontend only**, the parts of
`docs/P8_FRONTEND_SPEC.md` §2, §4 and §5 named below; everything else in that spec stands.

**Context.** The P8 console follows ROADMAP §15.4 strictly: matte graphite, a green/amber/orange/red
state ramp, no gradient, no glow, and bento layout C. The human found it too sparse and the state
treatment ugly (small dots and bars), wants something darker than graphite-black without a
traffic-light ramp, and asked for a livelier, "evenly full" console in the spirit of the references:
a left rail, one dominant central visual, a right-hand inspector, a bottom strip, glass tiles, and
colour concentrated in the data graphics.

**Decision.**

1. **Palette A, "Deep Ocean".** Base `#070B18` ink navy, surfaces `#101830` / glass `#16213F` at
   about 60 % opacity, text `#E8EEFF`, one UI accent ice `#7CC4FF`. **The state ramp becomes one
   cold-to-hot family**: normal `#5FD1E6` cyan, watch `#8C9CFF` periwinkle, suspicious `#B784FF`
   violet, critical `#FF4FA0` hot magenta. Critical is not red. It is marked as the most urgent
   state by being the hottest hue, the brightest element on screen, the only one that pulses, and
   always labelled in words. Colour literals stay confined to `tokens.css`
   (`test_frontend_offline.py`), under the same token names.
2. **Glow and gradients are allowed, under three rules** that keep them from reading as
   generated decoration: *one light source* (light originates in data — a flagged station, the
   live hero — and spills onto surfaces; chrome never glows on its own); *gradients stay inside one
   hue family* (no rainbow bars); *brightness follows importance* (critical is the brightest thing
   on screen, normal is quiet). This reverses §2's "gradient chrome, bloom, glowing rims" ban and
   ROADMAP §15.4's neon caution, deliberately and with these limits.
3. **Glass panels.** Backdrop blur, a 1 px bright inner edge and faint grain, over a base with
   luminous depth so the glass has something to refract. At most about four large glass layers on
   a screen. Hover brightens the edge and draws a soft sheen that follows the cursor.
4. **Layout: rail, hero, inspector, strip** replaces layout C. A left icon rail; a headline that
   states the network's situation in words; the India map as the hero; a right-hand inspector
   that always shows a station (the selected one, AWS-001 by default); a pipeline strip that shows
   how the newest verdict for that station was reached, stage by stage.
5. **State is shown as light, not blocks.** The five count tiles become a network ring with one
   segment per station. Stations on the map are orbs whose halo grows with severity. Rows and cards
   carry state as an edge light, a tint and a glass pill with the state in words. The dot grid under
   the map is removed.
6. **Numbers appear after their ring.** A ring or bar sweeps to its value; the figure appears at its
   real value when the sweep ends — never counted up through values nobody measured. With reduced
   motion the figure appears at once. §4's "data snaps" rule stands for every telemetry line.
7. **A monospace face for machine states only** — QC flags, pipeline stage tabs, statuses — bundled
   as `@fontsource-variable/jetbrains-mono`. Inter everywhere else.
8. **Six destinations**: Command Centre, Stations, Alerts, Sensor Health, FaultLab, and a new
   **Evidence** page (the benchmark results and figures, from `benchmarks/results/` only, §14.6).
   Station Detail and Alert Investigation remain drill-downs. The rail lists a destination only
   once its page exists.
9. **3D is allowed when the 3D is the data** (e.g. stations as light columns whose height is the
   live anomaly score), as an optional toggle built last, so the demo never depends on it.
   Decorative renders are out.

**Features adopted with the redesign**, each in its own plan after the Command Centre pilot is
approved: an extreme-weather-vs-sensor-fault split view; a presenter mode for §19's demo; the
corrected value shown with its band beside the raw value; the per-channel evidence radar with the
engine's narrative; a Ctrl+K command palette; a drift projection on Sensor Health ("time to
threshold under linear continuation, with a CI" — never a failure date, §20.1).

**Consequences.** The Playwright smoke and component tests that assert layout C, the count tiles
or marker navigation are replaced by tests that pin the same user-facing guarantees in the new
components — an unassessed station never counted or drawn as healthy, every station reachable, the
state named in words — never dropped. The Command Centre is built first and reviewed by the human
before the shell reaches the other pages.

---

## ADR-0093 — the Command Centre design is locked: `docs/design/command-centre-final.html`

**Date:** 2026-12-01

**Status:** Accepted. Human decision (2026-12-01): the current design is final.

**Context.** ADR-0092 opened the console redesign and required the Command Centre to be built
first and reviewed by the human before the shell reached the other pages. Nine mocks followed
(`docs/design/command-centre-mock-1.html` … `-9.html`), each iterating on the previous one, and
then `command-centre-final.html`, which consolidates mock 9 (mock 2's map, the decluttered
inspector, the app's own type).

**Decision.**

1. **`docs/design/command-centre-final.html` is the approved Command Centre design.** It is the
   reference the frontend implementation is built against and reviewed against. Mocks 1–9 are kept
   as history only; nothing is built from them.
2. **Where the final mock and ADR-0092 differ, the final mock wins.** In particular its tokens
   replace palette A: base `#0F0F11`, line `#1E1E22`, card `#1B1B1E`, chip `#2A2A2E`, text
   `#F2F2F2`, muted `#8B8B90`, soft `#B5B5BA`, accent ice `#5DB8F2`, normal `#43D18B` green,
   selection `#8B6CF6` violet, critical `#E5195E` crimson; Inter is the UI face. Colour literals
   stay confined to `tokens.css`. ADR-0092's rules that the mock does not contradict — light
   originates in data, state always named in words, numbers appear after their ring, the user-facing
   guarantees carried from P8 — stand.
3. **The design is frozen.** Further visual changes to the Command Centre need a new ADR; the pilot
   review gate in ADR-0092 is closed by this decision, so the shell may proceed to the other pages
   in the same visual language.

---

## ADR-0094 — building the locked Command Centre: what the mock did not decide

**Date:** 2026-12-01

**Status:** Accepted (implementation). The plan is `docs/plans/2026-12-01-command-centre-final.md`.

**Context.** ADR-0093 locked `docs/design/command-centre-final.html`. A static mock leaves some
things open that a live console must answer, and shows some controls whose features do not exist.

**Decision.**

1. **Watch and suspicious hues.** The mock shows only normal and critical stations. Watch is amber
   `#E8B04B` and suspicious orange `#F07A3C`: the ramp runs from green towards crimson and stays
   clear of the violet selection and the ice accent (`test_frontend_palette.py` asserts the two are
   distinct from every hue the design already gives a meaning to).
2. **Controls without a feature are left out, not drawn dead.** ADR-0092 rule 8 stands: the
   sidebar lists Command Centre, the station tree, Sensor health, FaultLab and "Inject a fault";
   the mock's Alerts and Evidence items wait for their pages. The header's search, presenter,
   export and overflow buttons and the inspector's "Compare" wait for their features.
3. **Default selection** is the most severe station (ties to the lower id), else
   `NARRATIVE_STATION`. An operator's choice from the map, the tree or the station table holds
   until they change it.
4. **The coherence card plots the verdicts the stream has delivered** (temperature against the
   derived dew point, up to the live store's capacity), with the saturation line Td = T drawn as
   the edge of the physically possible. Nothing is fetched or recomputed for it.
5. **"Last 30 days" ends at the station's last report**, not the wall clock, because the demo
   replays a recorded year; a lit block takes the hue of the most severe alert raised in it, and
   the count says "at least" when the alert list was cut short by paging.
6. **India stays credited (ADR-0087)** under the dot field: a faint outline path and the Natural
   Earth line. The view is fitted to the land, not to `INDIA_EXTENT`, so the country fills its
   frame.
7. **`CountTiles` is retired.** Its guarantee — an unassessed station is never counted as normal —
   is asserted by `situation.test.ts` and the Command Centre page test. The other pages keep
   `AppHeader` until the shell reaches them.

---

## ADR-0095 — SIH is over: P10 is dropped, the project continues as a portfolio piece

**Date:** 2026-12-01

**Status:** Accepted. Human decision (2026-12-01).

**Context.** ROADMAP §17.2's P10 ("Freeze") and its tooling rows (§17.2's skill table) exist for
the SIH 2026 demo hall: a deck, three demo rehearsals, a backup video, a judge Q&A drill, a booth
poster. The competition is over. The project's purpose is now a public, resume-grade repository.

**Decision.**

1. **P10 is dropped**: no feature freeze, no deck, no rehearsals, no backup video, no Q&A drill, no
   booth poster or SIH submission document. Items elsewhere in ROADMAP.md or this log that are
   owned "at P10" or due "before P10" are re-read as due before the work they describe is called
   finished, not as competition deliverables.
2. **What "done" means now** is what a reviewer of the public repository sees: the console
   complete in the ADR-0093 design, `main` green under `make ci`, an honest README (with the
   console's screenshots and the benchmark's generated numbers), and the existing limitations stated
   plainly.
3. **Everything else stands**: the execution loop, the forbidden actions, number provenance
   (§14.6), the scope locks (§2) and the refusal list (§20.1). The SIH framing in the README and
   ROADMAP remains as the project's history.
