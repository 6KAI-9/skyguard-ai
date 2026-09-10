# CLAUDE.md — SkyGuard AI operating instructions

**Full spec:** `docs/ROADMAP.md` (25 sections, the actual build contract). This file is the
distillation §0.2 requires — commands, conventions, invariants — kept short so it loads into
every session's context. When this file and ROADMAP.md disagree, ROADMAP.md wins; fix this
file. When ROADMAP.md and the official PS 26073 text (`docs/PROBLEM_STATEMENT.md`) disagree,
the official text wins — record the divergence in `docs/DECISIONS.md`.

## What this is

SkyGuard AI is a trust layer between an Automatic Weather Station stream and its consumers.
Per observation it answers: is this abnormal · why · is the instrument degrading · what's the
correct value. It keeps genuine extreme weather and rejects sensor failure that mimics it,
using thermodynamic coherence between T/P/RH rather than thresholds on any one variable
(ROADMAP.md §4, §10.4). SIH 2026, PS 26073, Software category, Disaster Management theme.

## Binding constraints (ROADMAP.md §3)

- **The build runs on an Active Development Sequence, not on the calendar (ADR-0025).** "Day X" in
  ROADMAP.md §17.2 is a **position in the build order**, never a date. The sequence advances only
  when work advances — a gap in activity **pauses** it and does not fast-forward it. So: never
  compute how "behind" the build is from elapsed wall time, never propose a feature cut on that
  basis, and never log a time-based cut question under "Open decisions". §17.2's **ordering**, its
  **cut list** (as a contingency for a deliberate scope reduction) and its **never-cut three** —
  extreme-event guard, ablation table, FAR measurement — all still stand; only its clock does not.
  The SIH26073 submission deadline is fixed by the organisers and sits outside the sequence; it is
  not a planning input and nothing is cut against it.
- Report progress as **items completed within the current phase**, and as what is green and
  reproduced. That is the only progress metric a sequential model admits.
- **Zero runtime budget.** CPU only, free datasets, no paid APIs/hosting. `docker compose up`
  on localhost is the deployment target. Colab/Kaggle free tier for training experiments only,
  never in the runtime path.
- 6-person team, one member (Kaustav) carries the ML core. **API contract frozen Day 2** so the
  other five are never blocked on ML.
- Demo must run with **no internet** — no live tile CDN, no live weather API, vendored data.

## Scope — locked decisions (ROADMAP.md §2). Relitigating any of these needs an ADR.

- **3 sensors + derived only**: T, P, RH measured; dew point `Td`, vapour pressure `e`, `e_s`
  derived. Not the 8-sensor maximalist version. A PR touching a 4th measured variable needs an
  ADR (this is flagged as the top scope-creep risk in §21).
- **LightGBM per-station is the primary temporal model.** GRU/LSTM is P3 and ships only if it
  measurably beats LightGBM on the sealed test set — otherwise report the negative result.
- **MICE / KNN imputation are baselines to beat** in the correction benchmark (§13.4), not the
  core correction method.
- **No pre-declared accuracy target** (no ">93% F1" anywhere). Severity-stratified metrics only
  (§14.2, §14.3) — a headline single number is a rejected pattern here.
- **Spatial IDW across stations is cut.** Optional reanalysis (ERA5) corroboration (§10.6)
  replaces it, and ships only if it measurably reduces FAR on the clean holdout.
- **No ESP32 / edge hardware in the core deliverable** — PS 26073 is Software category. Edge is
  a "future scope" slide only, on the argument that the ingestion API is source-agnostic.
- Say "**aligned with WMO-No.8 principles**," never "WMO-compliant." Never output a predicted
  failure date — only "time to threshold under linear continuation, with a CI." Trust score is
  a "product-level reliability index," not a scientific standard. Full refusal list: §20.1.

## The execution loop (ROADMAP.md §1)

Task-granular, not phase-granular:

1. Read `docs/STATE.md` → select the next unblocked task.
2. **Write the acceptance test first.** Watch it fail. A task without a failing test isn't a
   task, it's a wish.
3. Implement — typed, docstringed, **< 400 lines per module**.
4. Run the task's *exact* gate command. Capture stdout/stderr/exit code. Exit code 0 or it failed.
5. **PASS** → commit (conventional commit) → update `docs/STATE.md` and the phase checkbox. All
   phase tasks green → run the phase gate → `git tag -a phase-N-green -m "<gate command> exit 0"`.
6. **FAIL** → diagnose, add a minimal reproducing test, patch, rerun. **Max 3 cycles.** On the
   2nd failure, load `engineering:debug` before attempting the 3rd. On the 3rd failure: STOP,
   write `docs/BLOCKERS.md` (exact failing command, full traceback, 3 hypotheses tried, minimal
   repro snippet, what human input is needed), then move to an independent task. Never block the
   whole build on one stuck task.

**One phase per session.** `docs/STATE.md` is the handoff contract — if it doesn't fully
describe where you are, it's wrong.

## Forbidden actions (ROADMAP.md §1.1) — non-negotiable

- Never weaken, skip, `xfail`, comment out, or narrow a failing test to make a suite pass.
- Never mock, stub, or patch the unit actually under test.
- Never hardcode an expected value copied out of a (possibly wrong) actual program output —
  derive it independently, from a published constant, or hand-compute it.
- **Never hand-write a metric into any document.** Numbers enter documents only by programmatic
  copy from `benchmarks/results/*.json` (§14.6). CI greps for unsourced numeric patterns and
  fails the build.
- Never modify `data/raw/` or `faultlab/scenarios/test/` after they're sealed.
- Never `git commit --no-verify`. Never force-push `main`.
- Never add a dependency without a one-line justification in `docs/DECISIONS.md`.
- Never declare a phase green without the gate command's exit code 0 in the session transcript.
- Never block the build on network availability — fall back to the synthetic generator (§6.4)
  and log the fallback loudly.
- Never let a `TODO`, `FIXME`, `pass  # implement later`, or `raise NotImplementedError`
  survive into a phase-green tag.

## Testing invariants (ROADMAP.md §16)

- Every row of the behavioural test matrix (§16.1) is an automated test.
- Property tests (`hypothesis`): `Td ≤ T` always; every feature at time `t` computable from data
  `≤ t` (no leakage); fused score `∈ [0,1]` and channel contributions sum to 1; raw observation
  never mutated by a correction; generator/FaultLab output byte-identical for a fixed seed.
- Regression gates in CI: false-alarm regression (fixed clean fixture ≤ K alerts) and EEPR
  regression (real-extreme fixture stays unflagged) — these guard against "improved recall"
  silently meaning "now alarms constantly."
- Coverage floor: **90% on `backend/app/engine/`**, 70% elsewhere. `physics.py` is 100% or the
  build fails.
- Full gate: `make ci` = `ruff check` → `ruff format --check` → `mypy backend/app/engine` →
  `pytest -q` → `npm run lint` → `npm run build` → `docker compose build`. Nothing merges to
  `main` red, no exceptions.

## Key commands (wired during P0, Day 1–2 — not yet present as of bootstrap)

`make setup` · `make data` · `make data-verify` · `make faultlab-verify` ·
`make bench-baselines` · `make bench-ablation` · `make bench-report` · `make ci` ·
`docker compose up --build`

## Conventions

- Python 3.12, `uv` + `pyproject.toml` + `uv.lock`. Polars primary; Pandas only at boundaries.
- Files stay **under 400 lines**; split by responsibility when a module crosses it.
- One commit per green task. Conventional commits: `feat:`, `fix:`, `test:`, `docs:`, `perf:`,
  `refactor:`, `chore:`.
- Tag every phase gate: `git tag -a phase-N-green -m "<gate command> exit 0"`.
- `ruff` (lint+format), `mypy --strict` on `engine/` only.
- Timestamps: ISO 8601 UTC, timezone-aware, stored UTC, displayed IST. Never naive datetimes.

## Where to look for more

- `docs/ROADMAP.md` — the full 25-section build spec (this file is the distillation of it)
- `docs/STATE.md` — current phase, task checkboxes, last green commit SHA, next action, blockers
- `docs/DECISIONS.md` — append-only ADR log
- `docs/BLOCKERS.md` — escalations after a 3-strike repair failure
- `docs/PROBLEM_STATEMENT.md` — verbatim official PS 26073 text (§0.4); wins on conflict
- Repo layout: `docs/ROADMAP.md` §8. Team ownership: `docs/ROADMAP.md` §18.

## Tools and skills

- **Load the skill before the work, not after.** If an installed skill covers the task, invoke it
  first and let its checklist become the task's todo list. Say which one and why. A skill read
  from memory is not the skill — they change.
- **TDD is not optional and not conditional.** It is already step 2 of the execution loop above;
  load the TDD skill rather than approximating it. This covers every new module and every change
  to an algorithm, including bug fixes.
- **Skill *scheduling* is `docs/ROADMAP.md` §22**, and §22 is a phase→skill table, not a standing
  instruction to run everything continuously. `engineering:code-review` runs at **phase end**.
  Running it after every task spends the context §1.2 budgets and does not find more.
- **Do not refactor, restructure, or "tidy" outside the current task.** If it needs doing, it is
  the next task and goes in `docs/STATE.md`. §21 names scope creep as the top project risk, and an
  unprompted refactor is scope creep that arrives already committed.
- Several skills §22 names are **not installed** in this environment (`docs/STATE.md` §0.3). Use
  the nearest installed equivalent and record the substitution — §22's names are not literal.
