# STATE — the ledger

Updated after every green gate. If this file doesn't fully describe where the build is, it's wrong.

## Current phase

**P0 · Foundation** (ROADMAP.md §17.2, Days 1–2). Bootstrap (§0) complete except §0.5's last item.
The Day-2 contract freeze is **done and gated** (`4e8df45`, ADR-0010), ahead of its deadline. P0
cannot be *tagged* until `make ci` exits 0, which waits on the WSL blocker.

## Today

2026-08-30, still **pre-Day-1** (ROADMAP.md §17.2 sets Day 1 = 2026-08-31). Internal hackathon
deadline: 2026-09-20 (also the official SIH26073 submission deadline — see
`docs/PROBLEM_STATEMENT.md`). Hard feature freeze: Day 18 (≈2026-09-17).

## Task checkboxes — §0 Bootstrap

- [x] §0.1 — workspace + git init (`skyguard-ai/`, `docs/`, `benchmarks/results/`,
      `data/{raw,interim,processed}/`, `.gitignore`)
- [x] §0.2 — four operating files created (`CLAUDE.md`, `docs/STATE.md`, `docs/DECISIONS.md`,
      `docs/BLOCKERS.md`)
- [x] §0.3 — architecture + testing-strategy skills invoked before scaffolding. Produced ADR-0004
      (stack ratified; ECOD/uPlot/map renderer deferred with named decision points), ADR-0005
      (dual-target DB, append-only raw table), ADR-0006 (fusion + guard + exact XAI), ADR-0007
      (harness shape, gate ordering, number-provenance check design), plus `docs/TEST_PLAN.md`
      and `docs/TESTING_MATRIX.md`. *(The roadmap names `engineering:architecture` and
      `engineering:testing-strategy`; neither is installed in this environment, so the closest
      available equivalents were used — recorded here so §22's mapping isn't taken as literal.)*
- [x] §0.4 — fetch PS 26073 text → `docs/PROBLEM_STATEMENT.md`, diff vs §2 (ADR-0002, then
      superseded with verbatim official text + 3 findings in ADR-0003). No scope contradiction.
      ADR-0003 finding 3 is now closed by **ADR-0008** — the network-consistency view is accepted
      into P8 as a presentation-layer panel. Two follow-ups it creates are tracked below.
- [~] §0.5 — P0 feature work. All seven items are **written**; the last one cannot be **verified**
      on this machine. Breakdown under "§0.5 progress".
- [x] Freeze API contract + publish OpenAPI + mock server (**Day 2 hard deadline**) — done
      2026-08-30 in `4e8df45`, ahead of the deadline. Every §15.1 route implemented, published to
      `contracts/openapi.json`, served by a fixture mock, and **gated**: `make contract-verify`
      fails on any byte difference and runs inside `make ci-python`. Details in ADR-0010.

## Last fully green commit

`89153ab` — `feat: core schema — append-only observations enforced by database trigger`
(2026-08-30). This is the last commit at which `make ci` could complete: Docker was absent, so
`docker-build` reported SKIPPED and the target exited 0.

## This session's gate evidence — partial, and stated as such

The contract-freeze commit (`4e8df45`) is green on **`make ci-python` — exit 0**: ruff,
`ruff format --check` (54 files), `mypy` (no issues), `pytest -q` (**120 passed**), provenance
(7 files clean), `contract-verify` (`openapi.json` matches the live app, 1.0.0).
`make frontend-lint` and `make frontend-build` skipped cleanly — `frontend/` has no `package.json`.

The freeze gate was verified to **fail**, not merely to pass: drifting `contracts/openapi.json` on
purpose made `make contract-verify` exit non-zero with a diff naming the moved route, and it passed
again once restored. A gate only observed passing has not been observed working.

**`make ci` as a whole exits 2.** `make docker-build` now *fails* rather than skipping, because
Docker Desktop has since been installed on this machine but its engine cannot start — WSL is
missing. Full diagnosis, evidence, and the three steps a human must take are in
`docs/BLOCKERS.md`. **P0 must not be tagged green until that is resolved and `make ci` exits 0.**

## §0.5 progress

- [x] 1. `uv` project + `pyproject.toml`, P0 dependency floor only (ADR-0004). `uv.lock` committed.
      LightGBM installed clean on Windows — that was the build risk ADR-0004 flagged, now retired.
- [x] 2. `ruff` + `mypy --strict` on `engine/` + `.pre-commit-config.yaml` (ruff, mypy and the
      provenance check; pytest deliberately excluded per ADR-0007).
- [x] 3. `Makefile` — every gate command lives there and nowhere else (§8). Unimplemented phase
      gates (`data-verify`, `faultlab-verify`, `bench-*`) **exit 1** rather than fake a green.
- [x] 4. `scripts/check_number_provenance.py` (§14.6) + `scripts/coverage_floor.py`, both built
      test-first. Floors now live only in `[tool.skyguard.coverage-floors]`.
- [x] 5. `.github/workflows/ci.yml` invoking `make` targets, not re-spelling them.
      `.gitattributes` added: without it git checks the Makefile out CRLF and GNU Make fails on
      every recipe on the ubuntu runner.
- [x] 6. **DB models + Alembic** (ADR-0005). `stations` / `observations` / `corrections`, with the
      append-only rule enforced by **database trigger** on both backends — SQLite `RAISE(ABORT)`,
      PostgreSQL trigger function — not by the ORM. Acceptance suite
      `backend/tests/integration/test_schema_governance.py` runs the real migration and then
      attacks it with raw SQL: UPDATE and DELETE on `observations` both rejected, the original
      value verified unchanged afterwards, orphan corrections refused, duplicate
      `(station_id, observed_at)` refused, two stations sharing a timestamp allowed.
      Only the immutable spine is modelled; inference/alert/health tables arrive at P6–P7 by
      migration rather than being declared speculatively now.
- [~] 7. **Docker skeleton + `docker-compose.yml`** — written, reviewable, **not yet built**.
      `backend/Dockerfile` (multi-stage; pinned `uv==0.12.7`; `libgomp1`, because LightGBM's wheel
      fails at import without OpenMP; non-root; `PYTHONPATH=/app/backend`, the same import layout
      pytest uses), `frontend/Dockerfile` (Next.js standalone — **never exercised**, see below),
      `.dockerignore`, and `docker-compose.yml` with `db` (TimescaleDB, pinned `2.29.2-pg16`),
      `backend`, and a profile-gated `frontend`. Migrations run from the compose `command`, not the
      image `CMD`, so a bare `docker run` cannot silently migrate whatever database it is pointed
      at. Blocked on `docs/BLOCKERS.md` for verification.

### Two defects task 7 uncovered and fixed

1. **The container could never have migrated.** `Settings.sync_database_url` produced the sync URL
   by deleting the async driver suffix, turning `postgresql+asyncpg://…` into `postgresql://…`,
   which SQLAlchemy resolves to **psycopg2 — a package this project does not depend on**. The whole
   suite stayed green because it runs on SQLite, where the same deletion happens to be correct.
   `alembic upgrade head` would have raised `ModuleNotFoundError` on the first `docker compose up`.
   Fixed: `psycopg[binary]` added, the translation is now an explicit map that **raises** on an
   unknown async driver instead of emitting a URL that parses and then fails to import, and
   `backend/tests/unit/test_config.py` constructs a real PostgreSQL engine to prove it resolves.
2. **`pyproject.toml` cited an ADR-0009 that did not exist.** The rule "never add a dependency
   without a one-line justification" pointed at a missing document. **ADR-0009** now exists and is
   the dependency ledger for every runtime and dev package, including the psycopg reasoning.

### Two things left deliberately open

1. The migration has still only been *run* against SQLite. The PostgreSQL trigger branch is written
   but unexercised until the daemon starts — CI must run the migration suite against both
   (ADR-0005), and a conditional branch exercised on one backend only is a latent Day-17 failure.
   This is now a *smaller* gap than it was: `backend/tests/unit/test_compose_topology.py` checks
   what can be checked without Docker (build-context contents, pinned image, that the compose URL
   names a driver the settings object can translate, and that the frontend profile matches whether
   `frontend/` has an application).
2. `frontend/Dockerfile` has **never built anything** — there is no `package.json` until P8. Its
   compose service is behind the `frontend` profile so `docker compose build` does not fail on an
   empty directory. That gate is self-removing: `make docker-build` **exits 1** the moment
   `frontend/package.json` appears while `profiles:` is still in `docker-compose.yml`, because
   ROADMAP §17.2 P9 promises a literal `docker compose up --build` and a profile-gated service is
   silently not part of it. The Dockerfile's header states the two preconditions P8 must satisfy
   (`output: "standalone"` in the Next config, and a `public/` directory that exists).

## Next action

**Unblock the container gate, then tag P0.** The contract freeze is done, so the only thing between
here and a P0 tag is `docs/BLOCKERS.md`: `wsl --install` elevated, a restart, then `make ci` must
exit 0. Both steps need a human. Until then P0 stays untagged — §1.1 forbids tagging a phase green
without the gate's exit code 0 in the transcript.

**Then P1 (§6): data acquisition.** `make data` and `make data-verify` currently exit 1 by design.
The contract being frozen means the frontend, data and docs tracks are no longer blocked on the ML
core, which was the entire point of the Day-2 deadline (§15.1).

Two notes for whoever picks up the API next:

- `/health` (liveness, unversioned, used by the compose healthcheck) and `/api/v1/health`
  (readiness, frozen) are **different routes that must keep answering differently**. Readiness
  currently reports `ready: false` truthfully; wiring the real database and model-registry checks is
  P7. Do not collapse them.
- The mock in `backend/app/api/v1/fixtures.py` is **replaced, not extended**, when the engine lands
  at P6. Its handlers' signatures are the frozen contract; their bodies are not.

**P0 exit gate:** `make ci` green on an empty-but-wired repo; OpenAPI schema published; mock server
responds. The last two are now **satisfied**; `make ci` is still **not satisfiable** — see Blockers.

## Toolchain

`uv` 0.12.7 and GNU Make 4.4.1 work. **Docker Desktop is installed but its engine will not start:
this is Windows 11 Home, so Docker needs the WSL 2 backend, and WSL is not installed.** That is one
elevated `wsl --install` and one restart away, both of which need a human. See `docs/BLOCKERS.md`.

`make docker-build` no longer takes its "docker is absent" branch, since the CLI is now present —
it runs `docker compose build` and fails loudly. That is the correct behaviour and must not be
softened: ROADMAP §1.1 forbids a target that reports green without earning it.

## Carried follow-ups — not blockers, but they have deadlines

1. ~~**`GET /api/v1/stations/network-consistency` must be in the Day-2 contract freeze**
   (ADR-0008).~~ **DONE** in `4e8df45` — the endpoint is in the frozen schema and the mock.
2. ~~**Network-consistency graceful degradation is a testing-matrix row** (ADR-0008).~~ **DONE** —
   `TM-21` and `TM-22` in `docs/TESTING_MATRIX.md`, both GREEN. They must *stay* green when the real
   aggregation replaces the fixture at P8; that is why they were written now.
3. **"Energy Efficiency" is a scored PS criterion the roadmap never mentions** (ADR-0002). No
   architecture change needed — CPU-only LightGBM is already the efficient choice — but the deck
   (§23) and demo script (§19) must say so explicitly. Owner: QA/Docs (§18), at P10.
4. **`sqlite3.register_adapter` rejects naive datetimes outright** rather than guessing a timezone
   (§6.5). Worth knowing when the ingestion layer starts parsing external timestamps at P1: it
   raises instead of silently shifting a reading by five and a half hours.
5. **Remove the frontend compose profile at P8**, together with the guard in `make docker-build`
   and the "never exercised" header in `frontend/Dockerfile`. The guard will not let this be
   forgotten, but it fires as a build failure, so knowing why in advance saves a confused hour.
6. **Generate `frontend/src/types/api.ts` from `contracts/openapi.json`** at P8 (§8, ADR-0010).
   §8 is blunt about why: "hand-written API types drift and cause a Day-16 integration failure."
   The schema is published and gated, so this is now a one-command step — but nothing enforces it
   yet, because there is no `frontend/package.json` to hang `openapi-typescript` off. Wire it into
   `make frontend-lint`'s sibling target the moment the frontend is scaffolded.
7. **The five-station floor in the network-consistency panel is a judgement, not a measurement**
   (ADR-0010). It is exposed as the `minimum_stations` query parameter rather than buried, so P8 can
   revise it against the vendored network (§6.2) — with an ADR, since it is part of the frozen
   surface.

## Open decisions — need a human, not an agent

None currently open.

## Blockers

**One open.** `make docker-build` cannot run — WSL is not installed, so Docker Desktop's engine
never starts. Needs an elevated `wsl --install` and a restart. Blocks the P0 phase tag and nothing
else. Full entry in `docs/BLOCKERS.md`.
