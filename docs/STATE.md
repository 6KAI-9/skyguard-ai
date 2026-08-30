# STATE — the ledger

Updated after every green gate. If this file doesn't fully describe where the build is, it's wrong.

## Current phase

**P0 · Foundation** (ROADMAP.md §17.2, Days 1–2). Bootstrap (§0) complete except §0.5.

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
- [~] §0.5 — P0 feature work. Toolchain, gates, CI and the provenance check are done and green;
      DB models, Alembic and the Docker skeleton remain. Breakdown under "§0.5 progress".
- [ ] Freeze API contract + publish OpenAPI + mock server (**Day 2 hard deadline**)

## Last green commit

`1175fa8` — `feat: wire the P0 toolchain — uv, gates, Makefile, CI, provenance check`
(2026-08-30). Gate evidence: `make ci` **exit 0** — ruff, `ruff format --check`, mypy, pytest
(31 passed), provenance (7 files clean). All pre-commit hooks passed on the commit itself.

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
- [ ] 6. **DB models + Alembic, both targets** (ADR-0005). Append-only raw observation table;
      corrections in a separate table. Migration suite must run against Postgres *and* SQLite.
- [ ] 7. **Docker skeleton + `docker-compose.yml`** (backend, frontend, Postgres/TimescaleDB).

## Next action

Task 6 — DB models and Alembic. Acceptance test first, per the loop: a migration test that runs
the full upgrade against SQLite and asserts the raw observation table rejects an UPDATE, written
and failing before any model code exists.

**P0 exit gate:** `make ci` green on an empty-but-wired repo *(currently green, with the Docker
step skipped — see Toolchain below)*; OpenAPI schema published; mock server responds.

## Toolchain — one gap

`uv` 0.12.7 and GNU Make 4.4.1 were installed this session (winget) and both work. **Docker is
not installed on this machine**, so `make ci`'s final `docker compose build` step reports SKIPPED
and the P0 exit gate is **not fully satisfied**. `make docker-build` says so loudly rather than
passing quietly. Installing Docker Desktop needs an elevation prompt and usually a restart, so it
was left to a human — do it before the P0 phase tag, since `docker compose up --build` on a clean
clone with no network is the stated deliverable (§17.2 P9).

## Carried follow-ups — not blockers, but they have deadlines

1. **`GET /api/v1/stations/network-consistency` must be in the Day-2 contract freeze** (ADR-0008).
   The endpoint ships in the frozen OpenAPI schema and the mock server even though the panel itself
   is P8 work. Adding it after the freeze defeats the freeze (§15.1).
2. **Network-consistency graceful degradation is a testing-matrix row** (ADR-0008). When too few
   stations report at a timestamp the panel shows "insufficient network coverage", never a z-score
   computed from two stations. Added to `docs/TESTING_MATRIX.md` when the endpoint is built.
3. **"Energy Efficiency" is a scored PS criterion the roadmap never mentions** (ADR-0002). No
   architecture change needed — CPU-only LightGBM is already the efficient choice — but the deck
   (§23) and demo script (§19) must say so explicitly. Owner: QA/Docs (§18), at P10.

## Open decisions — need a human, not an agent

None currently open.

## Blockers

None. See `docs/BLOCKERS.md`.
