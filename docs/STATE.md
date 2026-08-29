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
- [ ] §0.5 — begin Phase 1 / P0 feature work (`uv` init, ruff/mypy/pre-commit, CI skeleton,
      DB models, Alembic, Docker skeleton) — **next action**
- [ ] Freeze API contract + publish OpenAPI + mock server (**Day 2 hard deadline**)

## Last green commit

`a851d12` — `docs: complete ROADMAP section 0.3 — initial ADRs + test plan` (2026-08-30).

## Next action

Begin §0.5 / Day 1. In order, each with its own failing-test-first gate where a gate is possible:

1. `uv init` + `pyproject.toml` with the P0 dependency floor only (ADR-0004: nothing speculative).
   Coverage floors go in `[tool.coverage]` here and nowhere else (ADR-0007).
2. `ruff` + `mypy --strict` on `engine/` + `.pre-commit-config.yaml` (ruff and mypy only — pytest
   is deliberately excluded, ADR-0007).
3. `Makefile` — every gate command lives here and nowhere else (§8).
4. `scripts/check_number_provenance.py` + wire into `make ci` (§14.6, design in TEST_PLAN §9).
5. CI skeleton `.github/workflows/ci.yml` invoking `make ci`, not re-spelling the steps.
6. DB models + Alembic, both targets (ADR-0005). Migration suite runs against Postgres and SQLite.
7. Docker skeleton + `docker-compose.yml`.

**P0 exit gate:** `make ci` green on an empty-but-wired repo; OpenAPI schema published; mock server
responds.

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
