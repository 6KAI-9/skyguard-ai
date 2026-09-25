# STATE — the ledger

Updated after every green gate. If this file doesn't fully describe where the build is, it's wrong.

## Current phase

**P9 · Benchmark + package** (ROADMAP.md §17.2's P9 row) is **OPEN — 6 of 9 items.** P9.0 came
first by the human's decision (2026-09-25): reconcile live detection with the benchmark *before*
the one sealed run, so that run measures the engine that ships. It is done (ADR-0083): serving now
scores identically to whole-record scoring, a flagged verdict is never NORMAL, a stuck sensor is
attributed to itself, and FaultLab's start and a humidity above saturation no longer break the
stream. **It also found the first thing P9 must decide before the sealed suite is opened** — the
offset event metric credits stacked tail offsets, so it cannot say whether an isolated offset is
detected (ADR-0083 §6). Work is on branch `p9-0-live-detection`.

### P9 ledger

- [x] **P9.0 — live detection reconciled with the benchmark** (ADR-0083). Five fixes, each with a
      test that failed first; the bundle was retrained to carry station histories and
      reproduced the same operating point and guard lambda.
- [x] **Decide how offsets are reported, before opening `test/`.** Human decision (2026-09-25):
      keep the sealed event metric with its caveat and add an isolated-offset measure beside it.
      Pre-registered in ADR-0084 before any code; `make bench-offsets` exit 0; findings in
      ADR-0085 — **isolated temperature and pressure offsets are essentially not detected**.
- [x] **Decide whether to improve offset detection before the sealed run.** Human decision
      (2026-09-25): **no model change before the sealed run.** The fixes are either out of scope
      (neighbour comparison, cut by §2) or trade false alarms (a level-shift view), and any of them
      would stale every P5 measurement including the human FAR audit. The weakness is reported
      as P9's lead limitation, with neighbour comparison and §10.6's ERA5 corroboration as future
      work.
- [x] **Bound `GET /alerts`** (carried from P8, ADR-0067 §4). `limit` (default and maximum are
      named constants in `api/v1/alerts.py`) and `offset`, newest first; `total` now counts every
      match before paging, so a client can see it holds one page. Contract and client regenerated.
- [x] **`test_main.py`'s readiness test depended on test order** — it read `app.state.runtime`
      without the lifespan. It now builds its own app with no bundle and runs the lifespan;
      `pytest backend/tests/unit/test_main.py` passes alone.
- [x] **`scripts/train_bundle.py` was over §8's 400-line ceiling.** The `sigma_r` derivation and
      seal check moved verbatim to `scripts/bundle_scales.py` and are re-exported; both files
      are under the ceiling and `test_training_runner.py` passes unchanged.
- [ ] **Open the sealed test suite and run the full benchmark once**; `BENCHMARKS.md` + figures.
- [ ] **`docker compose up --build` on a clean clone with no network** — the bundle now also
      carries station histories, which bears on open item 17 (bundle size).
- [ ] **README** (§17.2).

The phase before it:

**P7 · Backend service** (ROADMAP.md §15, §13.3; §17.2's P7 row) is **COMPLETE — 9 of 9 items,
tagged `phase-7-green`.** Every read endpoint serves the record (ADR-0056, ADR-0058 to
ADR-0061); an alert is a fault episode that closes on recovery (ADR-0062); the live socket relays
what ingest committed (ADR-0063); the stream simulator replays the demo year through ingest
(ADR-0064); FaultLab's button faults the running stream (ADR-0065) and lists every scenario it
ships (ADR-0066); and **§22's phase-end review is done — five findings, two fixed before the tag,
one withdrawn, two carried (ADR-0067)**, alongside the `services/inference.py` split ADR-0059 §5
required. **P7's gate is met on the half it can meet** — `pytest backend/tests/integration/api -q`
exit 0, 178 passed — and **the Playwright smoke is transferred to P8's ledger**, which is where a
frontend exists to drive it. The engine's serving path is complete, has somewhere to write, and now
writes. `services/registry.py` takes the fit out of the request path (**ADR-0049**),
`scripts/train_bundle.py` fills the bundle by composing the benchmarks' own decisions
(**ADR-0050**), and `services/inference.py` produces the frozen `InferenceVerdict` end to end
(**ADR-0051**, **ADR-0052**). **P7.3's migration lands the persistence half** (**ADR-0053**):
verdicts, alerts, sensor-health series and feedback, plus §13.3's audit trail — and with it a
widening of ADR-0005, because §13.3 asks for append-only over *history*, not over the raw reading
alone. **P7.4a puts the database in the request path** (**ADR-0054**) and **P7.4b closes the loop**
(**ADR-0055**): a posted reading is stored, a window is rebuilt around it, `infer` scores it, the
verdict is written and an alert is raised above the operating point. What remains in P7.4 is the
read side.

**Two tallies in this file have now been corrected the same way, and the rule is worth stating
once.** The header used to say "1 of 7" while the task list said 5; it was written at P7.1a and not
touched when 1b, 2a and 2b landed. The denominator then said 8 after P7.4 was split into three,
when the list below had carried nine top-level boxes since the split. **Both were found by counting
the checkboxes rather than reading the sentence, and both are corrected in place rather than
quietly re-based** — the rule that corrected P6's "5 of 6". A tally that drifts is the same failure
as a hardcoded status string (ADR-0054, ADR-0055 §2): it keeps rendering, nothing goes red, and it
is believed because it looks like a count.

**P7's gate has a half it cannot meet, and the human has now said how to tag it (2026-09-21).**
§17.2 asks for a Playwright smoke test against a frontend P8 has not built yet. **Decision: P7 tags
on the first half.** When the API is fully wired, mark P7 complete, tag `phase-7-green`, and
**transfer the Playwright smoke explicitly to the P8 ledger**, where a frontend exists to drive.
Leaving a second phase untagged beside P0 was judged the larger cost to the ledger's legibility.
The transfer is a move, not a drop: it is written into P8's checkboxes when the tag is cut, so the
obligation survives with the phase that can discharge it.

The phase before it, **P6 · Root cause, attribution and correction** (ROADMAP.md §12, §13) is **COMPLETE — 7 of 7 items**, tagged `phase-6-green` —
§12.1's stage-1 rule tree (ADR-0039), §12.2's faulty-variable attribution (ADR-0040),
§12.3's sensor health index (ADR-0041), **§13's corrector: the ensemble and its confidence gate**
(ADR-0042), **§13.4's correction benchmark** (protocol ADR-0043, findings ADR-0044), and **§12.1's
stage 2 measured against the tree** (protocol ADR-0045, findings ADR-0046): **stage 2 ships**, by the
rule registered before it existed, and **§12.4's trust score** (ADR-0047). The trust score is in
§17.2's P6 row but had no checkbox here until 2026-09-18, so the tally read "5 of 6" when it should
have read "5 of 7". **The phase-end review (§22) is done: three verified defects, all fixed before
the tag (ADR-0048).** §17.2's P6 gate is met on both halves at `301e912`, and the phase is tagged.
The phase before it, **P5 · Fusion, calibration, the extreme-event guard and the ablation table** (ROADMAP.md §11, §14.3;
§17.2's P5 row) is **COMPLETE — 12 of 12 items**, tagged `phase-5-green`. The fusion itself (`engine/fusion.py`, both
§11.1 variants), the significance layer §22 asks for (`eval/significance.py`) and **§14.3's ablation
table** are built and green: `make bench-ablation` exits 0 over the full system and all five ablation
rows, in both fusion variants. The protocol was pre-registered in **ADR-0030** before the first run,
and the run answered P5's opening questions — **no channel is redundant, so nothing is cut**; the
learned fusion beats the fixed weights on every metric and becomes the primary; Channel B earns its
place in the learned fusion while being overweighted by §11.1's blueprint vector; and Channel A is the
marginal channel, kept only by the rule's "either variant" clause. Calibration, the guard, the XAI
narrative and P5's four carried follow-ups remain.

**P4 · Channels** (ROADMAP.md §10.4, §10.5; §17.2's P4 row) is **done and tagged `phase-4-green`**, at
**8 of 8 items.** The shared channel contract (`engine/channels/base.py`, ADR-0020); **Channel A
statistical** (ADR-0021); the **per-channel benchmark runner** (ADR-0022); **Channel D thermodynamic
coherence** (ADR-0024), where §4's central claim became a measurement; **Channel E
persistence/context** (ADR-0026, its CUSUM replaced by ADR-0029), which closed both of D's blind spots
and found a fault type nothing had detected; **Channel B Isolation Forest** (ADR-0027), measured and
not earning its place on the single-channel table; **Channel C temporal residual** (ADR-0028), a
cross-fitted LightGBM per variable that is also §13's corrector; and the **phase-end code review**
(§22), whose four verified defects were fixed before the tag (ADR-0029). Phase gate at `e9bf29b`:
`pytest backend/tests/unit/channels -q` and `make bench-channels` — **both exit 0 over all five
channels**, the benchmark reproducing byte-for-byte.

**P3 · Features + Baselines** (ROADMAP.md §10.3, §13, §14; §17.2 Days 4–7) is **done and tagged
`phase-3-green`**. The Polars feature library, PROP-02's leakage test, the evaluation harness's
metric module, the `sigma_r` re-derivation P2 handed forward, and the five-rung baseline ladder.
`make bench-baselines` exits 0 and has written two results files whose metrics are byte-identical.
**The tag was held by the previous session on a misreading, now resolved in ADR-0019**: §17.2's P3
row does not contain the temporal model, and the "P3" attached to the deep model in §1 and §7 is a
priority tier, not a phase. LightGBM is Channel C, and Channel C is P4.

**P2 · FaultLab** (ROADMAP.md §9, §17.2 Days 3–5) is **done and tagged `phase-2-green`**. Nine
injectors, the §9.2 realism rules, the three §9.3 suites, label emission, and the six-part §9.4
gate. `make faultlab-verify` exits 0, and was verified to *fail* on a modified seal, an
out-of-range base rate, and a holdout violation. **P1 · Data** is done and tagged
`phase-1-green`. **P0 · Foundation is COMPLETE and tagged `phase-0-green` (2026-09-24)**, the
last phase to be tagged although the first to be written. It waited on `make docker-build`, which
could not run without a Docker engine; the engine now runs on this machine, and at P8.1 task 8
**`make ci` exited 0 end to end** — ruff, format, mypy, 1353 pytest passes, the frontend contract
check, lint and 25 Vitest passes, `next build`, and `docker compose build` of both images
(ADR-0075). The WSL entry in `docs/BLOCKERS.md` is marked resolved.

Starting P1 with the physics module rather than with acquisition is a dependency ordering, not a
reshuffle of §17.2: the synthetic generator (§6.4) derives RH from `e` and `e_s(T)`, and the
acquisition parsers need `units.py`'s conventions, so both sit downstream of §10.2.

## Sequence position

**The project runs on an Active Development Sequence, not on the calendar.** "Day X" in
ROADMAP.md §17.2 denotes a position in the build order, not a date. **The sequence advances only
when work happens** — a gap in activity pauses it, it does not fast-forward. §17.2's date-based
Day-12 reassessment trigger is **suspended**, and no feature is cut on the basis of elapsed wall
time. Human directive, 2026-09-11; recorded in **ADR-0025**, which supersedes §17.2's scheduling
column for all planning purposes.

**Where the build is, stated in sequence rather than in days.** **P4 · Channels is complete and
tagged** — the contract, the benchmark runner, all five channels and the phase-end review. **P5
(fusion, guard, ablation and evaluation) is complete and tagged `phase-5-green`, 12 of 12** — the
fusion, the significance layer, §14.3's ablation table and its sixth ladder rung, the guard and its
measured §14.3 row, **§14.4's real-label evaluation against NOAA's ISD flags** (the first time
anything here was measured against labels it did not generate), **§11.1's isotonic calibration**,
which is what lets the UI say "probability", all three of **§11.3's XAI layers**, **§14.1's
station-holdout split**, and **§14.4's clean-data false-alarm audit**, which a human carried out
because ADR-0033 decision 7 said an agent must not. **P6 · Root cause and correction is complete
and tagged, and so is P7 · Backend service — 9 of 9, `phase-7-green`. P8 · Frontend is next**, and
its ledger is open below with the Playwright smoke P7 could not discharge as its first checkbox.
P0 remains untagged on the WSL blocker, which is a deliberate deferral rather than an open blocker
(`docs/BLOCKERS.md`).

**Progress is measured by what is green, and all of it is.** Every gate exits 0, and every measured
number on the record has been independently reproduced at a later commit than the run that produced
it. **No remediation debt is being carried forward** — the next unit of work is new work, not
repair, which is the only progress metric that means anything under a sequential model.

**What still holds from §17.2, and what does not.** The **order** stands: P4 → P5 → P6, with the
channels that feed the extreme-event guard finishing before the guard is built. The **cut list**
stands as a contingency if scope is ever deliberately reduced — correction ensemble → root-cause
Stage 2 → health page → reanalysis channel — and the extreme-event guard, the ablation table and
the FAR measurement remain the three things that are never cut. What no longer applies is any
*trigger* that fires on elapsed calendar time.

**One external fact that a sequence model cannot move, recorded here so it is never a surprise:**
the SIH26073 submission deadline is fixed by the organisers, not by this project
(`docs/PROBLEM_STATEMENT.md`). It is not a planning input under this model and nothing is cut
against it — it is simply a date that exists outside the sequence.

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
`docker-build` reported SKIPPED and the target exited 0. Every commit since is green on
`make ci-python` but cannot clear `make ci` while the WSL blocker stands.

## Latest gate evidence — partial, and stated as such

**§17.2's P7 gate at the ledger commit this tag points at: met on the half it can be met on, and
the phase is tagged `phase-7-green`.**
- **`pytest backend/tests/integration/api -q` — exit 0**, 178 passed. Unlike P6's, this half of
  the gate is about the phase it belongs to: every one of these tests drives a real route against
  a migrated database, and the mock-server tests they replaced are gone.
- **"Playwright smoke passes against live backend" — not met, and deliberately not claimed.**
  There is no frontend to drive. Transferred to P8's ledger by the human decision of 2026-09-21;
  it is P8's first checkbox.
- **`make ci-python` — exit 0**, **1338 passed**, ruff and `ruff format --check` clean, `mypy`
  clean, provenance 10 files clean, `contract-verify` matching (1.0.0) — against the contract as
  **regenerated** by ADR-0067, which is the point: the gate proves the live app and the frozen
  document agree after a deliberate breaking move, rather than proving nothing moved.
- **No benchmark was re-run for this phase and none needed to be.** P7 adds no engine code and
  changes no measured number; `services/inference.py`'s split is a move `contract-verify` and
  1338 tests hold in place. The engine's numbers stand at their P6 reproductions.

**§17.2's P6 gate at `301e912` (the phase-end fixes): met, and the phase is tagged `phase-6-green`.**
- **`pytest backend/tests/integration -q` — exit 0**, 99 passed. Stated plainly: these tests cover the
  schema, acquisition and the API mocks. No P6 module is reached through the API until P7, so this
  half of the gate says little about P6 itself.
- **"Correction benchmark beats ≥3 named baselines" — met** on the re-derived §13.4 run, under both
  readings ADR-0048 computes.
- **Both re-runs reproduce byte-for-byte at `301e912`.** `20260918T155937Z-correction.json` matches
  `20260918T154513Z-correction.json`, and `20260918T155736Z-root_cause.json` matches
  `20260918T154231Z-root_cause.json`, in `results`, `protocol` and `config_hash`. Only `generated_at`
  and `git_sha` differ, and the reproductions name the commit that contains the fixes. That repairs
  the provenance, as predecessors' re-runs did.
- **`make ci-python` — exit 0** on the committed tree, **1142 passed**, `mypy` clean over **41** source
  files, provenance clean and contract matching. **`make cov-engine` — exit 0**, with
  `multivariate.py` fully covered.
<!-- threshold: ROADMAP §16.3 coverage floors, configured in [tool.skyguard.coverage-floors] -->

**At the earlier §12.4 trust-score commit** on 2026-09-18, on the tree committed as it: **`make
ci-python` — exit 0**, ruff and `ruff format --check` clean, `mypy` no issues over **40** source files,
`pytest -q` **1122 passed**, provenance clean, `contract-verify` matches (1.0.0). **`make cov-engine`
— exit 0** at the same tree (formatting-only change after it), clear of the engine floor, with
`trust.py` fully covered. <!-- threshold: ROADMAP §16.3 coverage floors, configured in [tool.skyguard.coverage-floors] -->

**At the earlier `516da8a`** (§12.1 stage 2 measured) on 2026-09-18, re-measured: **`make ci-python` —
exit 0**, ruff and `ruff format --check` clean, `mypy` no issues over **39** source files, `pytest -q`
**1089 passed**, provenance clean, `contract-verify` matches (1.0.0). `make cov-engine` was **not**
re-run at this commit: it adds no engine code.

**§12.1 is reproduced, so P6 carries no owed reproduction for it.** `make bench-root-cause` at
`516da8a` wrote `20260918T145644Z-root_cause.json`, whose `results`, `protocol` and `config_hash` are
identical to the committed `20260918T144706Z-root_cause.json`; only `generated_at` and `git_sha`
differ. The first run names `7d82648`, which already contains the runner, so no provenance repair was
needed. A same-commit re-run before this one matched too and was not kept, since it added nothing.

**At the earlier `50448aa`** (§13.4 reproduced) on 2026-09-16, **re-measured rather than carried over**
(ADR-0023). **`make ci-python` — exit 0**: ruff, `ruff format --check`, `mypy` (no issues over **37**
source files), `pytest -q` (**1057 passed**), provenance (10 files clean), `contract-verify`
(`openapi.json` matches the live app, 1.0.0). The contract check did real work again: ADR-0043 kept
`Decision` and `Smoothing` engine-local, and the gate's thresholds became public engine constants
without touching `app.schemas.common`. **`make cov-engine` — exit 0** at the same tree.
<!-- threshold: ROADMAP §16.3 coverage floors, configured in [tool.skyguard.coverage-floors] -->

**§13.4 is reproduced, so P6 carries no owed reproduction.** `make bench-correction` at `7148e6c`
wrote `20260915T202500Z-correction.json`, whose `results`, `protocol` and `config_hash` are identical to
the first run's `20260915T194502Z-correction.json`; only `generated_at` and `git_sha` differ.

**At the earlier `60aa010`** (§12.3's health index) the same gate was exit 0 over 1007 tests and 34
source files.

**At the earlier `2ad937d`** (§14.1's station holdout) the same gate was exit 0 over 960 tests and 31
source files.

**§17.2's P5 phase gate, at the closing commit: `make bench-ablation` — exit 0**, the full system and
all five removals in both fusion variants, and it returned the committed table **byte-identical** with
`config_hash` unchanged. That is the **third** reproduction of the frozen ablation (ADR-0030), and it
is the evidence `phase-5-green` is tagged against.

**P5's §14.1 gate at `2ad937d`: `make bench-holdout` — exit 0, and it reproduces.** Re-run at
`2ad937d`, every block came back **byte-identical** — differing only in `generated_at` and `git_sha`,
`config_hash` unchanged — and the re-run repairs the provenance as its six predecessors did: the
committed run names `7a1f428`, its parent, which does not contain `scripts/bench_holdout.py`.

**At the earlier `01997da`** (§14.3's sixth ladder rung) the same gate was exit 0 over 923 tests and
30 source files, with `make cov-engine` clear of the engine floor.

**One caveat about this block's own scope, stated rather than glossed.** The tree measured is
`01997da` **plus** the line-ending fix landed in the same commit as this text — `bench_baselines.py`
and `bench_channels.py` now write their results with `newline="
"` like the four newer runners, which
is why the ladder's own results file tripped the `mixed-line-ending` hook on its first commit attempt.
That fix changes how a file is encoded and **no measured number**; the ladder reproduced byte-identically
across it. The next feat commit re-measures from scratch regardless.
<!-- threshold: ROADMAP §16.3 coverage floors, configured in [tool.skyguard.coverage-floors] -->

**P5's §11.1 gate at `e56fa7e`: `make bench-calibration` — exit 0, and it reproduces.** Re-run at
`e56fa7e`, every block came back **byte-identical** to the committed run — differing only in
`generated_at` and `git_sha`, `config_hash` unchanged — and the re-run repairs the provenance the same
way its four predecessors did: the committed run names `28f5b95`, its parent, which does not contain
`scripts/bench_calibration.py`.

**At the earlier `e56fa7e`** (§11.1's calibration), the same gate was exit 0 over 916 tests and 30
source files, with `make cov-engine` clear and `calibration.py` clearing the engine floor on its own
with margin — unlike `guard.py` below. **At `76ab45a`** (§14.4's real-label evaluation) it was exit 0
over 886 tests and 29 source files, with **`make cov` — exit 0** against the general floor.

**P5's §14.4 gate at `76ab45a`: `make bench-isd` — exit 0, and it reproduces.** Re-run at `76ab45a`,
it produced `results`, `label_set`, `source_agreement`, `protocol` and the seeded `audit_sample`
**byte-identical** to the committed run — differing only in `generated_at` and `git_sha`, with
`config_hash`, the dataset manifest hash and the ISD manifest hash all unchanged. The re-run repairs
the provenance exactly as the ablation, Channel C and guard re-runs each did: the committed run names
`79b3986`, its parent, which does not contain `scripts/bench_isd.py`; the re-run names `76ab45a`,
which does. A seeded sample reproducing byte-for-byte is worth noting on its own — it means the
hand-audit a human starts from is a fixed artefact, not a fresh draw each run.

**At the earlier `df17cbb`** (§14.3's guard row), the same gate was exit 0 over 855 tests and 28
source files. That is 13 tests more than `81f01a1`'s 842, all of them from `df17cbb` — `dccfe84`
between them is docs-only.
**`make cov-engine` — exit 0** at the earlier `df17cbb`, re-run because the guard commit changed
`guard.py` and `guard_tuning.py`: clear of the engine floor overall. **`guard.py` itself lands on exactly the
floor, with no margin.** It clears on its own rather than being carried by the modules around it, but
unlike `fusion.py` it has nothing in hand — the next uncovered branch in it breaches the gate, and
nine statements and eight partial branches are currently unexercised. Worth knowing before §11.2 is
touched again.
<!-- threshold: ROADMAP §16.3 coverage floors, configured in [tool.skyguard.coverage-floors] -->

**P5's gate at `df17cbb`: `make bench-guard` — exit 0, and the row reproduces twice.** The debt
logged in the checkbox above is paid, and the re-runs repair the run's provenance as the ablation and
Channel C re-runs each did before it: the committed run `20260911T222900Z` names `dccfe84`, its
parent, which does **not** contain `scripts/bench_guard.py`. Two re-runs at `df17cbb`, which does,
produced `results`, `protocol`, `lambda`, both selection blocks and every digest **byte-identical** to
it — differing only in `generated_at` and `git_sha`, `config_hash` unchanged. The second was run on
2026-09-12, a day after the committed run, and was **observed rather than inherited**; the first was
found already on disk, unlanded, from the session that produced it. All three files are committed.
`λ` resolves identically every time: **0.35** on the learned fusion, and **refused outright** on the
fixed weights, where all twenty positive candidates break the recall floor. A negative result that
reproduces is still a negative result.

**At the earlier `0e72b89`** (the fusion and the ablation table), the same gate was exit 0 over 794
tests and 26 source files. **P5's gate at `0e72b89`: `make bench-ablation` — exit 0**, writing the full system and
all five ablation rows in both fusion variants. **The debt logged at `0e72b89` is paid: it
reproduces.** Re-run at `14feffd`, `make bench-ablation` produced `results`, `significance`,
`verdicts` and `protocol` blocks **byte-identical** to the committed run — differing only in
`generated_at` and `git_sha`, with `config_hash` unchanged. Both files are committed. The
reproduction also **fixes the run's provenance**, exactly as the Channel C re-run did: the first run
was performed before its own commit existed, so its `git_sha` names the parent `78ab5c4`, which does
not contain the ablation code; the re-run's names `14feffd`, which does. Every measured number on
this record now carries a reproduction at a later commit than the run that produced it.
**`make cov-engine` — exit 0** at `0e72b89`, re-run because the fusion adds a module to the measured
surface: clear of the engine floor, and `fusion.py` clears it on its own rather than being carried by
the modules around it. <!-- threshold: ROADMAP §16.3 coverage floors, configured in [tool.skyguard.coverage-floors] -->

**§17.2's P4 gate, both halves, at the earlier `e9bf29b`** (not re-run at `0e72b89`; no code either
half measures was changed by the fusion commit, which only added modules downstream of the channels): `pytest backend/tests/unit/channels -q`
— **exit 0**, 129 passed; **`make bench-channels` — exit 0** over **all five** channels, reproducing
the committed post-fix run byte-for-byte. **`make bench-baselines` — exit 0**, reproducing byte-for-byte.
No `TODO`, `FIXME`, `NotImplementedError` or implement-later stub in `backend/`, `scripts/` or the
`Makefile` (§1.1). `make cov-physics`, `make cov` and `make faultlab-verify` were **not** re-run this
session — no code they measure changed; their last green readings are the ones below.

**A local tooling trap, not a gate defect.** `make cov-engine` launched from the PowerShell tool
exited 2 twice: the recipe's `$(uv run python scripts/coverage_floor.py engine)` expanded to nothing,
so `--cov-fail-under` received no value and pytest refused to start. The helper alone prints its
floor and exits 0, and the identical recipe launched from Git Bash exits 0. The cause is not
established. **Run the Makefile's gates from Git Bash on this machine**; CI runs on Linux and is
unaffected.

**The five-channel benchmark reproduces, and so does the ladder, at the Channel C commit.** The
committed five-channel run was produced before `269b6d1` existed, so its `git_sha` names the parent
commit, which does not contain Channel C. Re-run at `269b6d1`, `make bench-channels` produced a
`results` block **byte-identical** to it — differing only in `generated_at` and `git_sha` — so the
numbers now also carry a provenance block naming the commit that produced them. `make bench-baselines`
reproduced its previous run byte-identically as well. Both reproduction files are committed.

**The baseline ladder reproduces exactly.** Re-running the gate five days after the committed run
produced a `results` block byte-identical to it — every rung, severity band, fault type and selected
operating point — differing only in `generated_at` and `git_sha`, with seed, config hash, dataset
manifest hash and sealed suite digest all matching. Both files are kept in `benchmarks/results/`.
This is the first observed *reproduction* rather than a claim that the provenance fields would allow
one (ADR-0019), and it has now happened a second time — the ladder was re-run again on 2026-09-11
and reproduced identically for the second time, three files deep.

**The channel benchmark reproduces exactly as well.** Re-running `make bench-channels` on
2026-09-11, two days after the committed run and at a different `git_sha`, produced a `results`
block byte-identical to it — Channel A's selected operating point, every severity band and every
fault type — differing only in `generated_at` and `git_sha`, with seed, config hash, dataset
manifest hash and sealed suite digest all matching. **Every measured number currently on this
project's record has now been reproduced at least once, on a later date than the run that produced
it.** That is the claim §14.6's provenance block exists to support, and it is now evidence rather
than design intent. **`make faultlab` — exit 0**
(3 suites × 9 stations, 92 labelled faults each); **`make faultlab-verify` — exit 0** on all six
§9.4 assertions. `backend/app/faultlab/` sits comfortably above the "elsewhere" coverage floor;
it is not covered by `cov-engine`, which measures `backend/app/engine/` only. <!-- threshold: ROADMAP §16.3 coverage floors, configured in [tool.skyguard.coverage-floors] --> **`make cov-physics` — exit 0** at
its full-coverage floor. **`make cov-engine` — exit 0**, comfortably clear of its floor. <!-- threshold: ROADMAP §16.3 coverage floors, configured in [tool.skyguard.coverage-floors] -->
**`make cov` — exit 0**, comfortably clear of its floor too. <!-- threshold: same as above -->
`make data` / `make data-isd` / `make data-verify` / `make data-profile` all exit 0 against the
real vendored datasets — `data-verify` now checksums both manifests.
`make frontend-lint` and `make frontend-build` skip cleanly — `frontend/` has no `package.json`.

Gates verified to **fail**, not merely to pass. A gate only observed passing has not been observed
working:

- **`make contract-verify`** — drifting `contracts/openapi.json` on purpose made it exit non-zero
  with a diff naming the moved route; it passed again once restored.
- **`make faultlab-verify`, on three of its six assertions independently.** Appending one byte to
  a sealed `test/` Parquet made it exit 1 with `SEALED SUITE MODIFIED` and both digests; editing a
  manifest's base rate to a deliberately out-of-range value <!-- threshold: a chosen break-test input, not a measurement -->
  made it exit 1 naming §9.2's range; declaring a holdout window over existing injections made it
  exit 1 counting the overlapping labels. All three restored to exit 0.
- **The §9.1 severity ladders, the SPIKE scope, and the permanence of CALIBRATION_OFFSET** —
  mutation-tested. Dropping the report-type filter, letting the last duplicate win, making NOISE
  ignore its seed, widening SPIKE to the whole window, and ending the calibration offset with its
  window each failed exactly the named test written to catch it, then were restored.
- **`make data-verify` on the ISD manifest** — appending one byte to `data/isd/AWS-003.parquet`
  made it exit 2, naming the file and printing both checksums; restoring the file returned it to
  exit 0.
- **The ISD field offsets and the two missing-value sentinels** — mutation-tested. Shifting the
  temperature slice by one character, and swapping the unsigned pressure sentinel for the signed
  one, each failed the specific test written to catch it; both were restored.
- **The SYNOP filter and the timestamp de-duplication** — mutation-tested the same way: removing
  the report-type filter, and letting the last duplicate win instead of the first, each failed
  exactly one named test.
- **`make cov-physics`** — a deliberately uncovered four-line function in `physics.py` dropped it
  below the floor, exit 2, naming the uncovered lines; removing the function returned it to full
  coverage. The recipe had never been capable of passing before this fix — see the P1 progress
  note below.
- **The `qc_layer0.py` range-check boundary logic and the generator's pressure clamp** — both
  mutation-tested by deliberately breaking them and watching the relevant test fail at exactly the
  right assertion, then restoring. Detail in their own P1 progress notes above.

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

## Task checkboxes — §6 / P1 Data

Gate for the phase: `make data-verify` · `pytest backend/tests/property -q` · profile committed.

- [x] **Physics module** (§10.2) + property tests (§16.2) — `2971906`. Alduchov–Eskridge
      coefficients, pure stdlib, fully covered, and the coefficients exported so §10.3's Polars
      expressions reference them instead of re-spelling the numbers. `Td ≤ T` is now enforced as a
      property across the whole admissible domain, not just at sampled points. Three findings in
      **ADR-0011**; the two that were real defects are listed below.
- [x] `units.py` (§6.5) — `714cf8d`. Timezone-aware UTC storage with IST display, the Kelvin and
      tenths conversions the §6.1 ladder needs, Pa→hPa, the §10.1 physical ranges, the station/MSL
      distinction, and the `AWS-###` form. Naive datetimes and offset-less ISO strings are refused
      rather than assumed: India is UTC+05:30, so a wrong guess shifts a record by five and a half
      hours. The ranges live here, not in the QC module, so the two layers cannot disagree about
      what a valid reading is.
- [x] Layer-0 QC (§10.1). `evaluate_range` (missing + physical bounds, the
      humidity lower bound correctly exclusive where T/P are inclusive), `evaluate_psychrometric`
      (Td<=T, exact — converts a corrupted-RH domain failure into `ERRONEOUS` rather than letting it
      raise), `evaluate_observation` (combines both, and deliberately skips the psychrometric check
      when temperature is already `ERRONEOUS` — running it anyway would misattribute a temperature
      sentinel's exception to humidity), `mask_erroneous` (the "mask first, compute second"
      primitive), plus the pure predicates `has_heartbeat_gap` / `is_time_monotonic` that P6/P7
      enforcement will call. Reuses `QCFlag`/`Variable` from the frozen contract rather than
      redefining them. Closes **TM-08**, **TM-11**, **TM-18**. Boundary logic mutation-checked, not
      just passing: an off-by-one and a wrong-inclusivity mutation each failed at exactly the
      boundary test written to catch it.
- [x] Synthetic generator (§6.4). Temperature: §6.4's formula verbatim, AR(1) synoptic noise at
      `rho ~= 0.9` hourly. Pressure: S2 semidiurnal tide (single 12-hour-period cosine, naturally
      peaking at both 10:00 and 22:00) plus a synoptic component — **mean-reverting, not a literal
      random walk** (ADR-0012: the property test needs `|dP/dt| < 10 hPa/h` for any duration, which
      an unbounded walk cannot promise), with a hard 9.5 hPa/h clamp as a structural guarantee on
      top, not a statistical hope. Humidity: vapour pressure `e` generated in log-space (positivity
      guaranteed, not checked) as the primitive state, `RH` derived and clamped to `[1, 100]`%.
      Deterministic per `(seed, station_id)` via SHA-256, not Python's `hash()` — reproducible
      across machines and processes, and different stations under one shared seed do not share a
      noise sequence (ADR-0012 §3). CLI at `--station --days --seed --out`, matching §6.4's literal
      example invocation. Byte-reproducibility verified at both the DataFrame level and the
      on-disk-Parquet level. The pressure clamp was mutation-tested: removing it and widening the
      noise made the property test fail with the exact violating delta named in the assertion.
- [x] Acquisition (§6.1) — **Meteostat and NOAA ISD both done.** `meteostat` added with an
      ADR-0009 line. Nine real stations vendored live (`scripts/data_acquisition.py`), all nine
      resolved by querying `meteostat.stations.nearby()`/`.meta()` against known city coordinates —
      not typed from memory — and confirmed within ~7 km of their named city. `make data` actually
      ran: **9 stations, ~315k rows, 0 fell back to the synthetic generator, 0 missing except one
      partial day at Srinagar.** Idempotency verified by running `make data` twice — the second run
      logged all nine as "up to date, skipping fetch." `make data-verify` passes on the real
      manifest. Three strong climate-zone candidates (Jodhpur/Thar desert, Shimla/Himalayan,
      Guwahati/NE monsoon) were researched and **excluded** — no real-observation hourly coverage on
      Meteostat, only model-forecast data, which would misrepresent the dataset. Full reasoning,
      including two independent confirmations that `pres` is MSL, in **ADR-0013**.
- [x] **NOAA ISD** (§6.1 source 2, the real-label validation set §14.4 depends on). `data/isd/` +
      `data/ISD_MANIFEST.json`, acquired live by `make data-isd`, nine stations over 2021–2024,
      checksums verified and idempotency confirmed (a second run skipped all nine). Full ISD, not
      ISD-Lite — **ISD-Lite ships no quality flags at all**, so it could not have served the
      purpose §6.1 names it for. SYNOP (`FM-12`) only, because every METAR record in these files
      carries a missing sea-level pressure. Parser (`scripts/isd_format.py`) and vendoring
      (`scripts/isd_acquisition.py`) are separate modules by the §8 400-line rule. Field offsets,
      sentinels and the 16-value quality-code domain were taken from NOAA's published format
      document, and the station USAF/WBAN pairs resolved against NOAA's `isd-history.csv` by
      coordinate, name and elevation rather than typed from memory. Everything measured, including
      where the set is thin, is in **ADR-0014** and `docs/ISD_PROFILE.md` (generated).
- [x] `make data` / `make data-verify` + `data/MANIFEST.json` (§6.3), including the idempotency
      §6.3 asks for ("skips anything already present with a matching checksum") — `is_up_to_date`,
      mutation-adjacent-tested via four cases (match / no prior entry / missing file / changed
      file). One documented, currently-dormant limitation: the manifest does not record the
      `--start`/`--end` span a station was fetched for, so it cannot detect a *range* change on a
      manually-invoked run; the Makefile's fixed `DATA_START`/`DATA_END` never exercise this gap.
- [x] `docs/DATASET_CARD.md` (hand-authored) and `docs/DATA_PROFILE.md` (**generated**, via
      `scripts/profile_data.py` / `make data-profile`, following the `export_openapi.py`/
      `BENCHMARKS.md` GENERATED-file pattern — §14.6 requires every measured number reach a
      document through a generated file, and a profile is nothing but measured numbers). The card
      states `pres` is MSL and points at the profile rather than restating its figures, so the two
      cannot drift apart. `data/demo/AWS-001-2024.parquet` committed (§6.3's zero-network demo
      fixture) — one real station-year, a slice of the vendored data, not a separate fetch.

### P1 progress — defects found so far

1. **`make cov-physics` could never have passed.** The recipe read
   `--cov=backend/app/engine/physics`. `--cov` accepts a directory or an importable module name and
   **not** a path to a single file, so it collected nothing and reported zero coverage against a
   full-coverage floor. P0 could not have caught this: with no `physics.py` in existence, "no
   data to report" and "nothing to measure yet" are the same output. Now `--cov=app.engine.physics`,
   with a comment saying why it differs from `cov-engine` immediately above it, where the directory
   form is correct.
2. **The physics module's declared domain was wider than its supported one.** `hypothesis` found
   `RH = 5e-324` — it passes `0 < RH`, then `RH/100` underflows to zero and `ln(0)` raises a bare
   `math domain error`. Separately, dew point missed exact saturation by one ULP in *both*
   directions, and the overshoot direction trips Layer-0 QC into flagging saturated air as
   erroneous. Both fixed in the module, both reasoned through in ADR-0011.
3. **The station-id validator accepted non-ASCII digits** (`85241bb`, found by the background
   security review of `714cf8d`). `^AWS-\d{3}$` matched `AWS-٤٢٣` in Arabic-Indic numerals,
   because Python's `\d` covers every Unicode decimal digit. The string validated, `int()` read
   its digits as 423, and it was still not string-equal to `AWS-423` — one station becoming two
   rows, cache keys that never hit, and a join silently dropping observations. Now
   `^AWS-[0-9]{3}$`, written as an explicit class rather than an `re.ASCII` flag a refactor could
   drop invisibly, with a round-trip test asserting the formatter and the validator agree across
   all 1000 identifiers.
4. **`units.py` duplicated the frozen contract's `PressureReference`** (`f322d39`). The Day-2 freeze
   already put it on the wire as `STATION`/`MSL`; `714cf8d` defined a second, incompatible one
   (`station`/`mean_sea_level`) before grepping for the name. `units.py` now imports the real one.
5. **`vapour_pressure` broke `e <= e_s` by one ULP** (`f322d39`), the same class of defect ADR-0011
   already fixed in `dew_point`: `e_s(T) * 100.0 / 100.0` does not reliably round-trip to `e_s(T)`.
   `hypothesis` is not seed-pinned, so this surfaced on a later run rather than the first one.
   Same treatment: saturation is answered directly.
6. **A pre-existing, previously-dormant logging defect in `backend/alembic/env.py`**, found while
   building acquisition, not caused by it. `fileConfig()` at its default
   `disable_existing_loggers=True` disabled every logger already registered in the process that
   `alembic.ini` does not name — under `pytest`, that is every application logger, since collection
   imports every test module (and every module-level logger) before a single test runs. It also
   unconditionally replaces the root logger's handler list regardless of that flag, which could have
   ejected `pytest`'s own capture handler. Found because a new acquisition test's log-capture
   assertion was the first thing in the suite to check logger state after a real migration ran.
   Fixed with the standard guard — only configure logging when nothing already has — so Alembic's
   own CLI still gets clean console output while `pytest` and the running app keep their own.
   Full reasoning and the mechanism of both halves in **ADR-0013 §5**; regression-tested by
   `backend/tests/integration/test_alembic_logging.py`, which runs a real migration and proves a
   logger created beforehand survives it.

## Task checkboxes — §9 / P2 FaultLab

Gate for the phase: `make faultlab-verify` (§9.4's six assertions). **Tagged `phase-2-green`.**

- [x] **`sigma_r` estimator** (`residual_scale.py`). §9.1 defines it from *temporal-model*
      residuals, which are P3, so injection takes it as an argument and never computes it, and a
      model-free second-difference estimator supplies it for now. Rejecting first differences is
      quantified, not asserted: on a noiseless daily cycle they report 6.6× more "noise". **The
      estimator over-estimates, which is the flattering direction** — ADR-0015 §1 carries this as a
      required P3 action: re-derive from model residuals and *regenerate* the suites.
- [x] **Nine injectors** (`injectors.py`), §9.1's taxonomy with its severity ladders transcribed
      and unit-asserted. Windows are half-open `[start, end)`. Two cross-cutting invariants are
      asserted for all nine rather than a chosen few: the input frame is never mutated, and the
      same seed gives byte-identical output.
- [x] **Label emission** (`labels.py`), §9.2's nine required fields, validated at construction and
      re-validated by the gate — labels can reach a Parquet by routes that never build a
      `FaultLabel`, and the gate must catch a bad row however it was produced.
- [x] **Scenario layer** (`scenarios.py`) — §9.2's realism rules, `benchmarks/scenarios/scenarios.yaml`
      parsed through the frozen `FaultScenario` contract so a scenario file that disagrees with the
      Day-2 freeze fails at build time rather than at the demo. Extreme-event holdout derived from
      each station's own distribution by a stated rule, every window carrying its reason.
- [x] **Three suites built and `test/` sealed** (§9.3). `make faultlab` over the nine vendored
      stations: 27 station-suites, one full stratified pass of every declared (fault type, band,
      variable) triple each. Achieved base rates, faulted-row counts and holdout-window counts are
      recorded per station in the committed `benchmarks/scenarios/*/MANIFEST.json` and
      `HOLDOUT.json` — measured numbers reach a document only through a generated file (§14.6), so
      they are deliberately not restated here. Every one is re-checked against §9.2's range by
      `make faultlab-verify`. `test/SEAL.json` committed; rebuilding a sealed suite to a different
      digest is refused rather than silently re-sealed.
- [x] **`make faultlab-verify`** — §9.4's six assertions, checked against the built artefacts
      rather than the builder. Unit tests prove `build_suite` behaves; the gate proves the files a
      benchmark will read are the ones it behaved into producing.
- [x] **PROP-05** now covers FaultLab as well as the generator, at the level §9.2 states it —
      whole-suite byte-identity, not per-injector. Ninety-two injections share one placement
      generator, so determinism of each part does not imply determinism of the whole.

### P2 progress — the decisions §9 did not make, and one defect

All six are reasoned through in **ADR-0015**. In brief: `sigma_r` cannot exist before P3 (§1);
§9.1's headline MULTIVARIATE example — "force RH so derived `Td > T`" — is **unreachable** in this
schema, because `Td` is always derived from `(T, RH)`, so it needs `RH > 100`, a plain range
violation Layer 0 catches without any multivariate reasoning, and §9.1's *other* example was
implemented instead (§2); §9.2's base rate and its mandatory stratification are only jointly
satisfiable on a long record, so a suite is one coverage pass and the rate is a ceiling (§3); a
permanent fault goes in the tail (§4); §9.1 gives three parameters for four bands in five of the
nine ladders (§5); sealing detects modification but cannot prevent reading (§6); §9.3 and §1.1
spell the scenario directory differently (§7).

**The defect (ADR-0015 §8).** The injectors first reported the *requested window* as the affected
rows rather than the rows actually touched, so a six-hour window around a one-sample SPIKE labelled
five clean observations as faulted — each of which would have scored as a miss, depressing recall
for a detector that was entirely correct. Caught by a label test asserting the label's window comes
from the injection rather than the request, which is precisely the asymmetry §9.2 makes label
completeness a gate for. Both directions are now regression-tested.

### P1 progress — defects found in the NOAA ISD work

7. **An acceptance test claimed provenance it did not have.** The ISD test file left uncommitted by
   the previous session documented its fixture as "a real, valid mandatory-section line ... verified
   byte-for-byte against a real file" and cross-checked against ISD-Lite values. It was
   hand-constructed, and its own `TOTAL-VARIABLE-CHARACTERS` prefix proved it: the prefix claimed
   100 variable characters where the line carried 53, which no real NOAA record does. The quoted
   "cross-check" values were the fixture's own values, so nothing had been checked against anything.
   Fixed by doing the verification for real — a file was downloaded from NCEI, the offsets confirmed
   against it and against NOAA's published `POS:` table — and the fixtures are now one verbatim real
   line plus one *labelled* synthetic line, both asserted to satisfy the length-prefix identity so a
   transcription slip in either fails loudly.
8. **It cited ADR-0014, which did not exist** — the same defect `pyproject.toml`'s missing ADR-0009
   reference was. ADR-0014 now exists and is where every ISD decision is reasoned through.
9. **It modelled NOAA's quality codes as integers.** Seven of the sixteen codes in NOAA's documented
   domain are letters (`A`, `C`, `I`, `M`, `P`, `R`, `U`), so `int(code)` would have raised part-way
   through a bulk file — on a *validation* dataset, where a crash mid-acquisition is most likely to
   be worked around rather than diagnosed. Codes are now stored as the raw character and interpreted
   through `quality_of`.
10. **§6.1's own source table is wrong, and `units.py` had copied the error.** §6.1 lists source 2 as
   "NOAA ISD / ISD-Lite" and credits the pair with shipping per-observation QC flags. ISD-Lite ships
   none — the flags exist only in full ISD. `units.tenths_celsius_to_celsius` had inherited that
   claim in its docstring. Both corrected; the functions themselves were right, since both products
   use scaling factor 10. Per `CLAUDE.md`, ROADMAP.md wins over this file but the *official source
   documentation* wins over an inaccurate roadmap gloss, and the divergence is recorded in ADR-0014.

## Task checkboxes — §10.3, §14 / P3 Features + Baselines

Gate for the phase: `make bench-baselines` producing a populated results JSON (§14.6). **Green,
and tagged `phase-3-green`.** §17.2 fixes the ordering inside the phase and it is not negotiable:
**the baseline ladder and the evaluation harness come before any model.** "You cannot tell if a
model helps without it." **The phase's boundary is settled in ADR-0019** — the temporal model is
Channel C and belongs to P4; the "P3" attached to the deep model in §1 and §7 is a priority tier,
not a phase. Do not re-open that as a scope question.

- [x] **Feature library** (`engine/features/`), §10.3's six families split across five modules by
      responsibility rather than kept as one file: `derive` (physics as Polars expressions),
      `temporal` (lags, first differences, the WMO pressure tendency), `rolling` (six statistics
      over four windows), `cyclic` (daily and annual), `context` (climatology z-score, run-length
      state, cross-variable sign product). `build_features` composes them in the only order that
      works, and each module raises rather than silently skipping a column whose input is absent,
      so a wrong order fails instead of producing a quietly smaller matrix.
- [x] **PROP-02, the leakage property test** (`property/test_no_leakage.py`). §16.2's "every
      feature at time `t` computable from data `<= t`", asserted end-to-end over the whole library
      rather than argued per module. It came *with* the library, as the previous ledger entry
      required, not after it.
- [x] **Evaluation metrics** (`app/eval/metrics.py`). §14.2's point-wise trio and PR-AUC, event
      level detection rate and median delay, false alarms per clean station-day, and EEPR with the
      graded companion the strict rate collapses — stratified by severity band and fault type as
      §14.3 requires. Six conventions §14.2 leaves open are settled in **ADR-0016** and asserted by
      tests whose expected values are hand-computed, not observed. The module holds no detector and
      no model, so every row of §14.3's table is scored by identical code.
- [x] **`sigma_r` re-derived and the suites regenerated and re-sealed** (ADR-0015 §1, carried
      out in **ADR-0017**). The estimator is now seasonally-adjusted persistence,
      `x(t-1) + x(t-24) - x(t-25)` — a one-step naive forecast that annihilates a linear trend and
      any 24-periodic shape exactly, so what it leaves is far closer to what a temporal model could
      not have predicted. It measured tighter than the second-difference estimator on all three
      variables at all nine stations; plain persistence and seasonal-naive both measured *looser*,
      which is the flattering direction, and were rejected on that evidence. `test/` was re-sealed
      once, before any benchmark existed, and the new seal records the digest it superseded.
- [x] **The baseline ladder** (§14.3) — fixed threshold, z-score, IQR fence, rolling MAD,
      Isolation Forest, in `app/eval/baselines.py`, all five scored through `app/eval/metrics.py`
      so no rung is advantaged by how it was measured. Each rung's operating point is chosen on
      `val` and applied unchanged to `test`, enforced by the runner rather than remembered
      (**ADR-0018 §1**). Metrics pool across the nine stations by event and by row, never by
      averaging station rates (**ADR-0018 §3**).
- [x] **`make bench-baselines`** — the phase gate, **exit 0**. Writes
      `benchmarks/results/<timestamp>-baselines.json` carrying the git SHA, seed, config hash,
      dataset manifest hash, sealed suite digest and hardware string §14.6 requires, plus every
      §14.2 metric stratified by severity band and fault type. The measured values live there and
      are deliberately not restated in any document.

### P3 progress — what the ladder actually showed

Two structural findings, stated without numbers because §14.6 requires the numbers to come from
`benchmarks/results/` and `docs/BENCHMARKS.md` is generated from it at P9.

**Every rung orders its event detection rate gross above severe above moderate above mild.** Five
independent detectors agreeing on that ordering is strong evidence that the suites, the labels and
the metrics are consistent with one another — it is the closest thing to an end-to-end check the
pipeline has before the model exists.

**The rungs split into "quiet but half-blind" and "sensitive but destroys the real extremes", and
none is both.** The plausible-range check never false-alarms and never touches a real extreme, but
sees only a minority of faults; the rolling-MAD rung sees far more and flags essentially every real
extreme event as a fault. That gap is exactly what §11's extreme-event guard exists to close, and
P4 now has it measured rather than asserted. It is also the argument for the whole project, so it
should be the shape of the results slide.

### P3 progress — one defect, in a test rather than in code

**An acceptance test asserted a behaviour it was structurally incapable of observing.** The
average-precision test for "a row with no score is excluded rather than ranked last" placed its
unscored row on a *clean* row. Hand-computing it showed the asserted value was wrong, and — worse —
that the fixture could not have distinguished the two policies at all, because a clean row ranked
last sits below every positive and so never touches the precision at any positive rank. Moving the
null onto a *faulted* row makes the two policies disagree, which is the only condition under which
the assertion means anything. Reasoned through in ADR-0016 §3.

The test was written by the previous session, left uncommitted, and never run. That is the second
time an unrun handover test has carried a false claim (compare P1 defect 7), and both were caught
the same way: by hand-computing the expected value instead of accepting it.

## Task checkboxes — §12, §13 / P6 Root cause, attribution and correction

Gate for the phase: §17.2's P6 row — `pytest tests/integration -q` and "correction benchmark beats ≥3
named baselines". **7 of 7 green; the phase-end review is done (ADR-0048); the gate is met; tagged `phase-6-green`.** (The tally read "5 of 6" until 2026-09-18: §12.4's trust score is
in §17.2's P6 row and never had a checkbox. Added rather than left out, the same drift the P5 tally
corrections were about.) Carried beyond the phase, and not counted in it: §13.3's audit trail (P7),
the corrector's generalisation answer, and the tree's blind classes (ADR-0046 §2), each its own work
under its own ADR.

- [x] **§12.4 — the trust score** (`engine/trust.py`), **ADR-0047**, registered before the module.
      `observation_trust` and `station_trust`, both integers on the frozen `TrustScore` scale, and a
      **product-level reliability index, explicitly not a scientific standard** (§12.4, §20.1).
      **Conclusive evidence alone may zero trust; circumstantial evidence may not.** A certain
      fault (the *calibrated* probability, never the raw score), an unscored row, every variable
      missing, or every variable physically impossible each reach zero. A dead-health sensor alone
      cannot. **No benchmark and no accuracy claim**: no label measures reliability, so the tests
      fix properties instead (bounds, the fixed points, monotonicity, recovery). Three load-bearing
      lines were mutation-checked, and one test had to be rewritten because its first fixture could
      not fail. Contract untouched; per-row wiring is P7.

- [x] **§12.1 stage 1 — the interpretable rule tree** (`engine/root_cause.py`), **ADR-0039**. Nine
      rules as an **ordered cascade, first match wins**, in §12.1's written order, emitting the
      `RootCauseType` enum frozen at P0. No labels anywhere, which is what lets it run on real
      observations. `UNKNOWN` is an answer rather than a failure. Turns `TM-07`, `TM-09` and
      `TM-10` GREEN in the testing matrix and `TM-05` partially.
- [x] **§12.1 stage 2 — the supervised LightGBM multiclass** (`engine/root_cause_model.py`,
      `eval/root_cause_eval.py`, `scripts/bench_root_cause.py`, `make bench-root-cause`). Protocol
      **ADR-0045**, registered before the model existed; findings **ADR-0046**. **Exit 0**, results in
      `benchmarks/results/20260918T144706Z-root_cause.json`, **`ships: stage2`**: the window
      bootstrap's lower bound clears zero on `test`, and on `val` too. The win is in-distribution on
      synthetic faults. Much of it comes from three classes the tree never, or almost never, names
      (`DRIFT`, `MULTIVARIATE_INCONSISTENCY`, `NOISE`). The tree stays as the label-free path. On
      clean rows it names a fault most of the time, so **root cause runs only on flagged rows**,
      and P7's wiring must enforce that.
- [x] **§12.2 — faulty-variable attribution** (`engine/attribution.py`), **ADR-0040**. §10.4's
      `ΔT / ΔRH / Δe` table first, per-variable residual magnitude second. **Two of the table's four
      rows name no sensor**, so `faulty_variable` is optional by construction — a layer that always
      answers turns every heat surge into a maintenance ticket. Pressure appears nowhere in §10.4's
      table and is reached only by the residual route, which is what §12.2's "plus per-variable
      residual magnitudes" is for. `attribution_confidence` is a **margin, not a probability**, and
      §15 keeps it a separate field from `calibrated_probability` for exactly that reason.
- [x] **§12.3 — the sensor health index** (`engine/health.py`), **ADR-0041**. Per **variable**, not
      per station, because "a station can have a healthy barometer and a dying hygrometer". Penalties
      are EWMAs so health **recovers** rather than ratchets. Drift by **Theil-Sen with Sen's
      distribution-free interval**, computed in numpy — scipy is still not a dependency. **There is
      no failure date and the type cannot express one** (§12.3's hard honesty rule, §20.1, and
      `CLAUDE.md` all forbid it): the outlook carries hours-to-threshold with an interval and a
      `basis` naming the linear-continuation assumption, and is `None` when the slope's CI spans
      zero. Turns **TM-05 and TM-06 GREEN**.
- [x] **§13.1 and §13.2 — the ensemble and the confidence gate** (`engine/correction.py`),
      **ADR-0042**. Three estimators fused by inverse-MSE weights measured on `val`, an empirical
      interval, and a gate whose **default is refusal**: every unmet condition, and every input that
      could not be computed, routes to manual review rather than auto-correcting on partial evidence.
      Two-sided smoothing is a **mode that must be asked for**; forecast-only is the default, because
      a default that leaks the future would inflate every §13.4 number invisibly. Raw is never
      mutated. Turns **TM-14 GREEN**.
- [x] **§13.4's correction benchmark** (`eval/imputation.py`, `eval/correction_table.py`,
      `scripts/bench_correction.py`, `make bench-correction`). Protocol **ADR-0043**, pre-registered
      and committed before the first number, with two corrections also made before it; findings
      **ADR-0044**. Every labelled cell masked for every method, ranking over common rows only, cells
      split by variable, the gate's thresholds **derived on `val`** and now shipped in the engine
      under a test that fails if they drift from the committed derivation. Reproduction: see the
      gate-evidence block.
- [ ] **§13.3's audit trail** — the nine-field correction row, raw never mutated, human overrides as
      `feedback` rows. Database and API work, so P7.
- [ ] **A generalisation answer for the corrector.** §14.1's holdout covers detection only; ADR-0038
      §5 says so explicitly, so §13 does not inherit it.

## Task checkboxes — §11, §14.3 / P5 Fusion, calibration, guard, ablation

Gate for the phase: `make bench-ablation` exit 0 with the ablation table populated (§17.2).
**12 of 12 green, gate confirmed at the closing commit, phase tagged.** (Eleven until 2026-09-13: the single "XAI narrative generator" line covered *two* of §11.3's
three layers, so finishing one of them could not be recorded honestly against one checkbox. Split
rather than fudged — the same drift the tally correction under ADR-0035 was about.) (The count read "3 of 10" until 2026-09-12: two checkboxes — the guard and its ablation row —
were added as they were built without the tally being moved, which is exactly the drift this line
exists to prevent.) §17.2 names two of this phase's items — the extreme-event guard and the ablation table —
among the three things that are never cut.

- [x] **The fusion** (`engine/fusion.py`). Both §11.1 variants: fixed weights over the blueprint
      vector, and a logistic regression fitted on the pooled `val` labels. Runs over any subset of
      channels, because each §14.3 ablation row removes one; the remaining fixed weights are
      renormalised so a removal prices the missing *evidence* rather than the missing weight. A
      silent channel enters as zero and only an all-silent row is unscored. `contributions()` gives
      §11.3's exact decomposition. ADR-0030 decisions 1–3.
- [x] **The significance layer** (`eval/significance.py`). §22's "significance of ablation deltas":
      McNemar's exact test for the paired binary outcomes (event detection, extreme preservation) and
      a paired station-week block bootstrap for precision, one-sided per metric and deliberately
      uncorrected. ADR-0030 decision 5.
- [x] **§14.3's ablation table** (`scripts/bench_ablation.py`, `make bench-ablation`). The full
      system and all five removals, both variants, each at its own `val`-chosen operating point.
      **Exit 0**, written to `benchmarks/results/20260911T210433Z-ablation.json`. All five rows were
      registered before the first run (ADR-0030 decision 7).
- [x] **Isotonic calibration on `val`** (§11.1), `engine/calibration.py` + `scripts/bench_calibration.py`,
      `make bench-calibration`. **Exit 0**, pre-registered in **ADR-0034**, results in
      `benchmarks/results/20260912T215404Z-calibration.json`. The word **"probability" is now
      unlocked** for `calibrated_probability` — and only for it; the raw fused score stays an
      *anomaly score* everywhere, forever. §11.1's four display bands are measured for occupancy
      *and* for what they actually contained, which turned out to be the most useful thing in the
      run — see the progress note.
- [x] **The extreme-event guard** (§11.2), `F* = F · (1 − λ·G)` — **built and measured.** Four of
      §11.2's five terms (`engine/guard.py`) and `λ`'s tuner (`eval/guard_tuning.py`), pre-registered
      in **ADR-0031** and corrected twice by their own benchmark in **ADR-0032**. Coherence
      multiplies and the other three average, so §11.2's "decisive term" is structural rather than
      aspirational. Term 5 (reanalysis) is absent rather than stubbed: it is gated on §10.6, which is
      not enabled.
- [x] **§14.3's "+ Extreme-Event Guard" row** (`scripts/bench_guard.py`, `make bench-guard`).
      **Exit 0**, written to `benchmarks/results/20260911T222900Z-guard.json`: the ungated and guarded
      rows for both fusion variants, at one held operating point, with `λ`'s full refusal list beside
      the choice. A separate runner from the ablation deliberately — the ablation is the guard's
      frozen baseline, and a test asserts this runner's ungated row reproduces the ablation's `full`
      row exactly, so a drift in either is a failure rather than a silent inconsistency. **The owed
      byte-for-byte reproduction is paid** — twice, at `df17cbb`, one of them observed a day later
      rather than inherited from the session that produced it.
- [x] **§11.3's narrative generator — layer three** (`engine/narrative.py`), **ADR-0036**. The
      paragraph §11.3 calls "what wins the judging round", generated from the evidence bundle and
      never hardcoded. Mostly refusals by design: it will not name a fault type §12 has not supplied,
      it drops any clause whose evidence is missing and names the gap in `Narrative.omitted`, and
      "physically impossible" is reserved for an actual `Td <= T` violation.
- [x] **§11.3's TreeSHAP — layer two** (`TemporalChannel.attribute`), **ADR-0037**. Exact, via
      LightGBM's own `pred_contrib`, so no `shap` dependency was added for something the model
      computes itself. **All three of §11.3's layers now ship**, and the narrative's feature clause
      says what TreeSHAP actually attributes: the *expectation*, never the anomaly. KernelSHAP on the
      Isolation Forest stays refused (§11.3's own words, recorded in ADR-0037 decision 5).
- [x] **§14.1's station-holdout split** (carried follow-up 11), `scripts/bench_holdout.py`,
      `make bench-holdout`, **ADR-0038**. **Exit 0**, results in
      `benchmarks/results/20260914T125650Z-holdout.json`. Leave-one-station-out rather than the
      literal seven/two, because nine stations make the answer depend on which two of thirty-six
      pairs were picked. **The answer is that generalisation to an unseen station costs essentially
      nothing** on the learned fusion — see the progress note, including what was *not* held out.
- [x] **§14.4's ISD real-label evaluation** (carried follow-up 12), `eval/real_labels.py` +
      `scripts/bench_isd.py`, `make bench-isd`. **Exit 0**, protocol pre-registered in **ADR-0033**
      before the first number, results in `benchmarks/results/20260912T205641Z-isd.json`. SkyGuard's
      flags are **strongly and significantly concentrated on the rows NOAA independently called
      suspect**, on both fusion variants, by a one-sided Fisher exact test. The per-variable split
      ADR-0033 required is where the interesting part is — see the progress note below.
- [x] **§14.4's clean-data false-alarm audit** (carried follow-up 13). **Done by the human**,
      2026-09-14, on the seeded `audit_sample` block `make bench-isd` writes — which is what
      ADR-0033 decision 7 required: the one item in §14 that deliberately needs human judgement, and
      the one an agent must not grade for itself.
      <!-- threshold: §14.4's own sample size, an input, not a measurement -->
- [x] **The ladder's "Temporal residual alone" rung** (carried follow-up 14), `eval/baselines.py`,
      **ADR-0035**. §14.3's baseline ladder is now **complete at all six pure rungs**, measured in
      `benchmarks/results/20260913T011435Z-baselines.json`. The five prior rungs reproduced
      **identically** under the new `config_hash`, which ADR-0035 decision 3 registered as a check
      rather than an expectation.

### P6 progress — §13.4 measured: a one-hour corrector, and the offsets no method can rank

The benchmark ran under **ADR-0043**, committed (`afe408f`) before a single number existed. Every
figure is in `benchmarks/results/20260915T194502Z-correction.json` and none is restated here (§14.6).

**Four things the pre-registration caught before the run.** Checking the previous session's draft
against the scenarios changed the protocol. One fault type dominates the scored hours, so summaries are
means over cells. Fault windows are long, so abstaining is reported and the ranking uses only common
rows. `COMMUNICATION` labels name no variable. And the shipped spread limit was one number across three
units. Two more corrections came while building, still before any number: the stated reason for
standardising KNN's inputs was wrong, and a test showed it (unit invariance is the property that
holds). And a fault × band cell would have pooled three units, so cells are split by variable too.

**What the run found** (ADR-0044):

* **The ensemble corrects the first hour of a gap and nothing after it**, exactly as registered.
  Channel C loses `lag_1h` from the second masked hour, and the quorum fails.
* **Every calibration-offset cell is unranked.** FaultLab's offsets run to the end of the record, so
  interpolation, which may not extrapolate, answers none of them. The largest fault type by hours has
  no ranking, and the protocol is not relaxed to manufacture one.
* **Where methods can be compared, the ensemble leads on all three variables**, with interpolation
  close behind on humidity. **KNN and MICE lose to it and to plain interpolation almost everywhere**,
  so §2's "baselines to beat" is substantiated. Comparable rows are few per cell, and no significance
  test was registered or added after the fact.
* **The spread limit barely filters.** The multivariate estimator is by far the least accurate, and the
  weights correctly silence it, but it still sets the spread. The derived limit admits almost every
  answered row.

**Debt carried, named rather than hidden.** A gap-filling mode (the ensemble is a one-hour corrector).
A multivariate estimator or spread definition that makes the gate informative. `_MIN_SENSOR_HEALTH`,
which an error budget cannot derive. And a generalisation answer for the corrector. Each is its own
work, measured by ADR-0043 unchanged.

### P6 progress — §13's corrector, where declining to answer is the feature

`engine/correction.py` builds §13.1's ensemble and §13.2's gate under ADR-0042. TM-14 is GREEN.

**Refusal is the default, and that is the whole design.** §13's title is "confidence-**gated**
correction" and §13.2 puts its own emphasis on the else-branch: "DO NOT auto-correct". So the
auto-correct path is reached only by satisfying every condition affirmatively — and an estimator that
could not be computed, an absent health reading or an unformable interval each routes to review. The
usual way this code fails is the opposite: missing inputs quietly become zeros, and the threshold
comparison then passes for the wrong reason.

**Two-sidedness is a mode, and the safe one is the default.** §13.1 allows the local baseline to use
both sides when correcting *historical* data and forecast-only when *streaming*. Getting that backwards
is the most damaging error available here: a streaming correction that averaged over the following
hours would have used the future, and every §13.4 number computed from it would be inflated with
nothing downstream revealing it. `FORECAST_ONLY` is therefore the default and two-sidedness must be
requested.

**A unit error the tests caught.** The multivariate estimator reconstructs the suspect variable from
its companions, and the first implementation added a **standardised** companion shift straight onto a
value in degrees. A perfectly calm record was displaced by more than a degree, the estimators
disagreed, and every row went to review — the gate working correctly on a broken input. The shift is
now measured in the companions' typical variation and applied in the suspect's own, which is both
dimensionally right and the sentence you would say out loud: the others moved a tenth of their usual
swing, so expect this one to move a tenth of its usual swing.

**And a test that would have asserted nothing.** The two-sided check originally compared a mid-series
row, where a symmetric median simply cannot move: the trailing half plus the row itself always
outnumbers the forward half, however wild the future. It would have passed or failed for reasons
unrelated to the leak it was written to catch. It now checks an early row, where the forward window can
dominate, and asserts the default mode is untouched by the same future.

**What §13 still owed** at this point — the benchmark and the threshold derivation — is delivered in
the section above. §13.3's audit trail is database work at P7.

### P6 progress — §12.3's health index, and the failure date that cannot be written

`engine/health.py` closes §12.3 under ADR-0041, so **all of §12 ships except stage 2's optional
classifier**. TM-05 and TM-06 are both GREEN.

**Per variable, because a station is not one instrument.** §12.3's own emphasis — "a station can have
a healthy barometer and a dying hygrometer" — and averaging those produces a number that says
"somewhat fine", which is the least actionable thing the system could emit. Station-level aggregation
is §12.4's trust score and is a separate question.

**Theil-Sen with Sen's interval, in numpy.** §12.3 refuses OLS and asks for the estimator that "yields
a confidence interval for free", and the interval is load-bearing rather than decorative: TM-06
requires the slope's CI to **exclude zero** before a drift counts as real, and an estimator without one
could not express that at all. scipy is still not a dependency — the same refusal ADR-0033 made for an
exact test and ADR-0037 for TreeSHAP.

**The prohibition is structural, not advisory.** §12.3's hard honesty rule — "**Never output a
predicted failure date**" — appears in the roadmap, in §20.1's refusal list and in `CLAUDE.md`, which
is a fair measure of how easily a UI-minded change breaks it. `DegradationOutlook` therefore has **no
date field and no way to construct one**; it carries hours-to-threshold with an interval and a `basis`
string naming the linear-continuation assumption, and is `None` whenever the slope's CI spans zero —
there is no trend to extrapolate, and extrapolating one anyway is the overclaim. A test asserts the
output exposes nothing date-shaped, because keeping the rule in three documents while a dataclass
carries the field is exactly how it would fail.

**A defect of a kind this phase has now produced twice.** The instability penalty first measured the
*level* of step size rather than its **excess** over the typical step, so a perfectly healthy sensor
paid a standing charge for the crime of changing at all and could never reach full health. That is the
same mistake §12.1's NOISE rule made — measuring a level where the specification means an excess — and
it was caught the same way, by a test asserting the obvious property rather than by reading the code.

**And a fixture that was wrong rather than the code.** Once the penalty was corrected, a "clean"
sensor still scored below 100, because the fixture was a sawtooth whose reset step is several times its
own median — real instability. The fixture now uses regular steps. Worth recording because the first
instinct was to weaken the penalty further, which would have been fixing the code to match a bad test.

**One thing deliberately not done.** `DegradationRisk` lives in `app.engine.health`, **not** in
`app.schemas.common`, because that module feeds the OpenAPI document frozen at P0 and gated
byte-for-byte by `make contract-verify`. A new enum there would be a contract change arriving as a side
effect of an engine item. `contract-verify` is green, which is the evidence it worked.

### P6 progress — §12.2 attributes a sensor, and two of §10.4's four rows attribute none

`engine/attribution.py` closes §12.2 under ADR-0040. §10.4's decision table is the specification, and
§10.4 is right that it is "your fault-attribution engine, your extreme-event guard, and your XAI
narrative all at once".

**The shape of the module is the table's two silent rows.** Rows three and four conclude "real event —
preserve": a genuine warm-air advection raises `T` while `e` holds, so `RH` falls to compensate. An
attribution layer that always names a sensor would convert every heatwave into a maintenance ticket,
in the single field an operator is most likely to act on. On §10.4's own worked example — `T` 31 to 55
at unchanged `RH`, which implies vapour pressure tripled — it names temperature at full confidence; on
the advection case it names **nothing** and says why.

**Pressure is not in §10.4's table at all**, which is easy to read as an unimplemented branch. It is
not: §12.2's "plus per-variable residual magnitudes" is the second route, and pressure is reached only
through it. Both routes report which one fired, so the verdict is auditable rather than merely stated.

**A constant that a test caught before it reached anyone.** The confidence saturates at 1 once the
winning margin reaches a set size, first set at six standardised units — barely above §9.1's *mild*
rung of three. Every fault above trivial therefore reported `1.00`, which is a field that looks
certain while carrying nothing. It is now §9.1's **gross** multiple, so a mild spike earns a modest
confidence and only a textbook case reaches 1. §15's example payload shows `0.91`, which should have
been the clue and was not.

**And the word it does not get.** `attribution_confidence` is a margin between the leading candidate
and the runner-up. It is **not calibrated and is never a probability** — ADR-0034 spent a whole P5
item earning that word for a field that was, and §15 keeps the two apart so they cannot be confused.

**§11.3's narrative needed no change.** It has always taken `root_cause` and `faulty_variable` as two
independent optional fields, so with §12.1 and §12.2 both green it can now state a full assessment
instead of the refusal it printed throughout P5.

### P5 progress — the unseen-station question is answered, and the "unmeasurable" note was wrong

`make bench-holdout` exits 0; numbers live in `benchmarks/results/20260914T125650Z-holdout.json`
(§14.6). ADR-0038 fixed the protocol before the first number.

**This ledger was wrong for two phases and the correction is the first thing to record.** Follow-up 11
carried the claim that §14.1 was not merely unmeasured but **unmeasurable**, because every channel is
fitted per station. That conflated two kinds of fitting with very different exposure. The five
channels are fitted on each station's **own clean record with no labels at all**, so nothing crosses
between stations and no FaultLab label reaches them — that is not leakage, it is what a per-station
unsupervised detector is supposed to do. What *has* seen every station is the **supervised and tuned
layer**: the learned fusion's coefficients, the operating point and the guard's `λ`, all fitted on
pooled `val` labels. That layer is exactly what can leak, and it is exactly what is measurable.

**Leave-one-station-out, not §14.1's literal seven/two** — a logged deviation. §14.1's "1–10 / 11–15"
assumes fifteen stations; with nine, a seven/two split makes the answer depend on which two of
thirty-six pairs were chosen. Every station is instead the unseen one exactly once. It is affordable
for a structural reason: the channels are per-station and unsupervised, so they are fitted **once** and
reused by all nine folds, and only the logistic regression, the threshold and `λ` are re-derived.

**The answer: on the learned fusion, being unseen costs almost nothing.** Across all nine folds the
mean change in pointwise F1 is a few ten-thousandths, the worst single station loses about one F1
point, and several stations come out marginally *better* held out than in the shipping fit. That is
the outcome ADR-0038 registered as the strongest version of §14.1's answer — evidence that the five
coefficients carry transferable structure rather than station-specific quirks, which is what §4 claims
the physics-led design buys. The fixed-weight variant has only a threshold to transfer and most of its
stations move by exactly zero, which is the expected behaviour of a single scalar chosen on pooled
data.

**Two things this does not say, and the results file says so in its own protocol block.** It does not
say the system works on a station with **no data** — every channel still fits itself to the unseen
station's own clean record, and a station with no history has nothing to fit. And it does not say
§14.1's question is closed for the *correction* stage, which is P6 and has no holdout yet. The claim
is precise: the fusion, the operating point and `λ` transfer to a station whose **labels** were never
seen.

**Nothing already measured changes.** The ablation, the guard row, §14.4's evaluation and §11.1's
calibration are untouched; this adds a table rather than revising one, and the shipping configuration
remains the all-station fit — a model that deliberately ignored eight ninths of its evidence would be
worse on every station.

**Reproduced.** Re-run at `2ad937d`, `make bench-holdout` returned every block byte-identically,
`config_hash` unchanged, all nine folds.

### P5 progress — §11.3 is complete, and the attribution explains the forecast rather than the fault

`TemporalChannel.attribute()` closes §11.3's second layer, so all three now ship: the exact
decomposition (with the fusion), TreeSHAP over Channel C's LightGBM, and the paragraph.

**No new dependency.** LightGBM's own `pred_contrib=True` returns exact TreeSHAP contributions plus a
trailing base value. Adding the `shap` package for something the model computes itself would have cost
a dependency against §3's zero-budget, CPU-only constraint, and §11.3 asks for TreeSHAP rather than
for a particular library.

**The correctness decision was routing, and it would have been invisible if wrong.** Channel C is
cross-fitted (ADR-0028): a row inside block `i` is predicted by `fold_models[i]`, the one model that
never trained on it, and rows outside every block by the full model. Attributing with the full model
while `_route` had used a fold model would produce a fluent, exact, **wrong** explanation — an exact
account of a prediction that was never made. The attribution reuses the identical routing, and the
test that proves it is the same one that proves exactness: contributions plus base value must
reconstruct what `predict()` returned, which is only true if the same model produced both.

**The wording decision matters as much as the routing.** TreeSHAP here attributes the *predicted
value*, and `s_C` is built from the residual around it. So a large `lag_1` contribution means
"yesterday is why we expected 31.8" — **not** "lag-1 caused the anomaly". Those are near opposites, and
the second is the reading careless phrasing invites in front of a judge. The narrative clause therefore
introduces these features as what shaped the *expectation*, and a test asserts the paragraph never uses
causal language about them.

**§11.3's explicit refusal is now recorded in code, not only in the roadmap.** KernelSHAP on the
Isolation Forest is "slow, approximate, and adds nothing you don't already get exactly"; Channel B's
share is already exact through layer one. ADR-0037 decision 5 exists so a future "explainability
improvement" has to argue against a decision rather than fill an apparent gap.

**No reproduction is owed** — this produces no benchmark and no results file.

### P5 progress — §11.3's paragraph, and the sentence it refused to write

`engine/narrative.py` turns the evidence bundle into the plain-language paragraph §11.3 calls "what
wins the judging round", under ADR-0036 and §11.3's own instruction: **generate it from the evidence,
never hardcode it.** No model, no language model, no clock — the same bundle produces the same string
byte-for-byte, because §18 transcribes this into a deck and a sentence that drifts between runs is one
nobody can check.

**The architecture had already been built for it, which is worth noting because it was not luck.**
`ChannelOutput.evidence` was documented from the start as carrying "the intermediate terms the XAI
narrative names", and `ExtremeEventGuard.terms()` describes itself as "what §11.3's narrative quotes".
Channel C publishes its prediction and standardised residual per variable, Channel D its
supersaturation, `Δe` and Mahalanobis distance, and the guard its four terms. Assembly, not invention.

**Most of the module is refusals, and that is the design.** A fluent paragraph is the easiest place in
the system to assert something the evidence does not support and the hardest place for a reader to
catch it. So it **will not name a fault type it was not handed** — §12.1's root-cause tree is P6, and
contributions say which *evidence* fired, never what *broke*; a high coherence share is equally
consistent with a temperature spike, a humidity sensor failure and a genuine micro-front. Absent a
root cause it says so in the assessment sentence rather than guessing one. Any clause whose evidence
is missing is **dropped and named** in `Narrative.omitted`, so a short paragraph is visibly short for
a reason. And "physically impossible" — the strongest sentence in the product — fires only on a
genuine `Td <= T` violation.

**A defect the first draft shipped, caught by reading the output rather than the tests.** With all
twenty-two tests passing, rendering a *real heat extreme* produced a paragraph asserting that vapour
pressure had moved "inconsistent with a change of this size in the air itself" — on an observation
where the guard reported coherence and corroboration both high and the calibrated band Normal. The
clause fired on `Δe` merely being **present**. But vapour pressure moves during real weather too:
presence is a magnitude, not a verdict. The verdict now has to come from the verdict-bearing term, and
when the guard says the thermodynamic relationship holds, the paragraph agrees with it instead of
talking over it. Two tests pin it, and a third pins the case where a magnitude arrives with no verdict
at all — the number is reported and nothing is concluded from it.

That is ADR-0036 decision 4 one level down from where it was written. The decision anticipated the
strongest claim; the defect was in the second-strongest, which nobody had thought to gate.

**Layer two is not built and the checkbox was split to say so.** §11.3 has three layers: the exact
decomposition (shipped with the fusion), TreeSHAP over Channel C's LightGBM, and this paragraph. One
checkbox covered two of them, so finishing one could not be recorded honestly. §11.3 is also explicit
that KernelSHAP on the Isolation Forest is **not** to be built — "slow, approximate, and adds nothing
you don't already get exactly."

**No reproduction is owed.** This item produces no benchmark and no results file; it is code, tests
and a contract about what may be said.

### P5 progress — the ladder is complete, and the fixed-weight hybrid loses to a plain range check

`make bench-baselines` exits 0 over all six of §14.3's pure rungs; numbers live in
`benchmarks/results/20260913T011435Z-baselines.json` (§14.6). ADR-0035 fixed what the rung is before
it was measured.

**It is a baseline, not Channel C, and the ladder itself settled that.** Rung 5 is a plain
`IsolationForest` fitted on the frame it scores — it is not Channel B as it ships. Every rung is
self-contained by construction, because the ladder's question is "can a simple standard method do
this?" while the *component's* contribution is already priced by the ablation's `−C` row. Answering
the ablation's question twice and the ladder's not at all would have been the easy mistake.

**The rung differences at 24 hours, deliberately making itself hard to beat.** A lag-1 residual on
hourly weather is dominated by time of day and would flag dawn and dusk on every clean day; seasonal
persistence cancels that. It also makes the baseline *strong* — ADR-0028 had already measured seasonal
persistence as tighter than Channel C's own LightGBM forecaster. A ladder exists to be beaten, and
beating a straw man proves nothing.

**The headline the completed ladder now supports.** The **learned** hybrid beats every one of the six
baselines on F1, average precision and false-alarm rate, and by a wide margin rather than a
whisker — which is exactly the claim §14.3 was built to let the deck make, now resting on six measured
rows instead of five.

**And the finding nobody asked for: the fixed-weight hybrid is beaten by the simplest rung on the
ladder.** `Fixed threshold` — a plain physical-plausibility range check — scores a higher pointwise F1
than the blueprint's fixed-weight fusion, at perfect precision, zero false alarms per station-day and
**complete extreme-event preservation**, because it only ever fires on values that are physically
impossible and so never touches real weather. That is a **fourth independent indictment of the
blueprint weight vector**, arriving from a direction none of the first three came from: ADR-0030's
ablation found it mispriced, ADR-0032's guard could not be applied to it at all, ADR-0034's display
bands came out empty on it, and now it loses to a range check. The learned variant remains primary and
this is more evidence for that, not a new decision.

**The new rung itself is mid-pack and preserves almost no extreme events**, which is the honest and
expected result: a genuine extreme *is* a large departure from the same hour yesterday, so a seasonal
persistence detector cannot tell one from a fault. That is §11.2's entire reason for existing, stated
by a baseline rather than argued.

**A defect the tests caught, and the second time this project has hit it.** The first implementation
guarded a degenerate spread with `<= 0.0`. An exactly-24-periodic series differences to floating-point
dust — residuals near `1e-15` — and dividing dust by dust produced scores around 11 on a perfectly
clean daily cycle. **ADR-0017 §4 records this project doing precisely this before**, when a fixture
built from exactly-24-periodic sinusoids drove FaultLab's `sigma_r` to about `1e-13`. The guard is now
a floor relative to the variable's own magnitude, and two of the tests that found it had themselves
been written with flat and exactly-periodic fixtures — repeating the same mistake in the test layer.
Both now carry seeded aperiodic noise, which is the fix ADR-0017 §4 also landed on.

**Reproduced.** Re-run at `01997da`, `make bench-baselines` returned every block byte-identically,
`config_hash` unchanged, all six rungs — and the re-run repairs the provenance the way its five
predecessors did: the committed run names `4da51e9`, its parent, which does not contain the rung.

### P5 progress — calibration earns the word "probability", and the display bands indict the fixed weights

`make bench-calibration` exits 0; numbers are in
`benchmarks/results/20260912T215404Z-calibration.json`, not here (§14.6). ADR-0034 fixed the protocol
before the first number, including the control that makes the headline interpretable.

**The transparent baseline was the badly-calibrated one, by a wide margin.** The fixed weighted sum's
expected calibration error falls by roughly two orders of magnitude once calibrated; the learned
fusion's was already small, because a logistic regression emits something probability-shaped by
construction, and calibration improves it only modestly. §11.1's rule — "before that, it is an
*anomaly score*" — was aimed at exactly this, and the fixed variant is the one it was protecting
users from.

**§11.1's four display bands are where the real product finding is.** On the **learned** fusion the
bands come out monotone and meaningful: the observed fault rate climbs steadily from Normal through
Watch and Suspicious to Critical, and Critical is faulted in the overwhelming majority of its rows.
"Critical" means something to an operator. On the **fixed weights** the same four bands are close to
unusable — **Critical is empty, Suspicious holds a couple of dozen rows**, and essentially the entire
record sits in Normal. A four-band display built on that variant would show three bands that never
light up. This is independent evidence for the learned fusion as primary, arriving from a different
direction than ADR-0030's ablation and ADR-0032's guard, both of which also found the blueprint
vector mispriced.

**The pre-registered optimism hypothesis was refuted, and the refutation is the point.** ADR-0034
decision 3 cross-fits the calibrator because the learned fusion is itself fitted on `val`, and said in
advance that the optimism "may well be negligible" but that "probably negligible" is an assumption
this project measures. Measured: **the cross-fitting removes nothing.** The fixed variant's optimism
comes out at *exactly* zero — the control behaving as designed, since nothing is fitted there — and
the learned variant's is very slightly **negative**, meaning the naive in-sample calibrator is
marginally *better* on `test`. Five coefficients fitted on hundreds of thousands of rows leave no
overfitting to remove, and folding costs each calibrator a fifth of its data.

**The cross-fitted calibrator ships anyway, and that is deliberate.** Switching to the naive one now
would be choosing a protocol after seeing which produced the nicer number — the exact move ADR-0030,
ADR-0031 and ADR-0033 each refuse. The difference is at the fifth decimal place. Cross-fitting stays
as the correct default for a fusion fitted on the calibration set, and the measurement stands as
evidence that it costs nothing here.

**ADR-0034's decision 6 was wrong when written, and its own test caught it.** The draft claimed that
because isotonic regression is monotone it "cannot reorder rows", so every ranking metric is
"unchanged by construction". Average precision moved on the first run. Monotonicity forbids
*inverting* a pair, not *merging* one — and merging is most of what isotonic does; on the fixture that
caught it, four hundred distinct scores collapsed onto sixteen. The ADR now records the wrong version
alongside the correction. **What actually keeps §14.3's frozen ablation, the guard row and §14.4's
evaluation valid is narrower**: those tables score the *raw* fused score, and calibration adds a field
rather than replacing one. §15's payload carries `score` and `calibrated_probability` separately for
precisely this reason.

**Reproduced.** Re-run at `e56fa7e`, `make bench-calibration` reproduced every block byte-identically,
`config_hash` unchanged.

### P5 progress — §14.4's real-label evaluation agrees with NOAA, and the split says where

`make bench-isd` exits 0 and the numbers live in `benchmarks/results/20260912T205641Z-isd.json`, not
here (§14.6). The protocol was fixed in **ADR-0033 before the first number existed**, including which
metric would be the headline and which outcomes counted as acceptable, so nothing below is a story
chosen after seeing the answer.

**The headline: SkyGuard's flags concentrate hard on the rows NOAA called suspect.** On both fusion
variants the enrichment — the detection rate on ISD-positive rows against the detector's own flag rate
on the same record — is several times above 1 and the one-sided Fisher exact p-value is very small.
This is an unsupervised, physics-led detector agreeing with an operational QC system that has never
seen it, on real observations, at an operating point chosen against synthetic faults. It is the
prepared answer to "your faults are synthetic, so how do you know it works?", and it is now measured
rather than asserted.

**Enrichment, not precision, and the reason was registered in advance.** NOAA flags a tiny fraction of
these rows. Precision against a label set of that prevalence is near zero by arithmetic whatever the
detector does, and F1 inherits it; quoting either would be a misleading answer to the very question
this evaluation exists to answer. ADR-0033 decision 5 fixed that before the run, along with the
statement that enrichment at or below 1 would be reported as the result.

**The per-variable split is where the real finding is, and it is not flattering everywhere.** ADR-0033
decision 2 required the breakdown precisely because a pooled figure would hide it:

* On **temperature and pressure** — the two variables SkyGuard actually *measures* — both variants
  agree with NOAA strongly and significantly, the learned fusion most sharply of all.
* On **dew point**, which carries the large majority of this network's flags, the **learned fusion
  detects not one of them**. The fixed weights do detect some. Dew point is a *derived* quantity here
  (§2: T, P, RH measured; `Td` and `e` computed), so NOAA is flagging a measured instrument reading
  while SkyGuard is looking at a number it reconstructed from two others.
* Because the pooled positives are dominated by those dew-point rows, the pooled enrichment is
  **dragged down, not inflated**, by including them. The headline is conservative.

**A defect in the yardstick, found by measuring the join instead of assuming it.** ADR-0033 decision 1
requires the runner to re-measure source agreement every run. It earned itself immediately: at **eight
of the nine stations the two records carry the same temperature in virtually every row**, but at
**AWS-005 they agree on under a tenth of rows**, differing by several degrees at the extreme. For that
station the join is pairing *different observations*, so NOAA's verdict there is about a reading this
build does not hold — the premise of decision 1 fails for AWS-005 specifically. ADR-0014 §7 had
already recorded that station as the one with no usable pressure; this is a second, independent
problem with it, and it was not previously known.

**The protocol was not changed in response.** AWS-005 stays in, because removing a station after
seeing the results is exactly the post-hoc edit ADR-0030, ADR-0031 and ADR-0033 each forbid. What
changed is **disclosure**: source agreement is now written per station as well as pooled, so the
weakness is visible in the file rather than in someone's memory. And the result does not rest on it —
AWS-005 contributes a small minority of the fixed variant's detections and **none at all** of the
learned variant's, and the fixed result is independently significant at seven of the eight
contributing stations.

**Two honest limits, both registered before the run.** ISD contributes an independent **verdict**, not
an independent **dataset** — these are the same observations, carrying a second opinion — and the deck
must say it that way (ADR-0033 decision 1). And the channels are fitted on the record they are scored
on, which can only suppress enrichment, never manufacture it, so these figures are a **lower bound**
(decision 9).

**The debt is paid in the same breath.** Re-run at `76ab45a`, `make bench-isd` reproduced every block
byte-identically — including the seeded `audit_sample`, which matters more than it sounds: the
disagreement rows a human is asked to classify are a fixed artefact, not a fresh draw each run, so an
audit and its conclusions stay attached to a reproducible sample.

### P5 progress — the ablation put every channel at risk of removal, and every one survived

`make bench-ablation` exits 0 and the verdicts are in ADR-0030; the numbers are in
`benchmarks/results/20260911T210433Z-ablation.json` and are not repeated here (§14.6). What the run
settled:

**No channel is cut.** Each of the five removals causes a significant drop on at least one metric in
at least one variant, so §14.3's cut instruction has no trigger. That is a result rather than a
non-result: the rule that could have cut each channel was written before any of the evidence existed.

**The learned fusion is the primary; the fixed weights are the baseline row.** It is better on every
reported metric at once, which is the answer §11.1 asked the numbers for. The fixed vector is **not**
re-tuned in response — a hand-tuned "fixed" variant is a learned fusion that hides its fitting.

**Channel B's open question from ADR-0027 is answered, and the answer depends on the variant.** In the
learned fusion B earns its place. Under the blueprint's fixed weights, removing it *improves* five of
the six reported metrics. B is not dead weight; it is overweighted by a vector nobody fitted, and the
learned fusion is where that is corrected.

**Channel E is the largest contributor to the learned fusion** despite carrying the blueprint's
smallest weight, and **Channel D dominates the fixed weights**, as §4 predicted. The blueprint
ordering is not the evidence's ordering.

**Channel A is the marginal channel.** Under the learned fusion its removal is significant on none of
the three metrics. It is kept only by ADR-0030 decision 6's "in either variant" clause — which was
fixed before the numbers, so it is applied as written. **A is the first channel to re-examine** if the
question is reopened, and reopening it needs its own pre-registration.

**One limitation is recorded rather than repaired** (ADR-0030). The three tests are one-sided: they
detect that a removal *hurts* and cannot conclude that a channel *actively harms* its system — which
is exactly what `−B` shows under the fixed weights. The rule is not rewritten after seeing its own
answers; the finding is handed to the learned fusion and to §11.2's guard.

### P5 progress — the guard is built, and its own benchmark corrected it twice

§11.2's gate exists (ADR-0031) and **not one guard number does.** That ordering is the point: the
pre-guard ablation was produced and reproduced first, so the "+ Extreme-Event Guard" row has a fixed
table to be measured against rather than one that moves with it.

**Four of §11.2's five terms.** Coherence intact (`Td <= T`, `Δe` small *or* smoothly varying, `Td`
continuous), persistence with structure, bounded rate of change, cross-variable corroboration against
§11.2's three named signatures. Term 5, reanalysis agreement, is **absent rather than stubbed** —
§11.2 gates it on §10.6 and §2 left that optional and unenabled, so a stub would be a
`NotImplementedError` waiting to breach §1.1.

**Coherence multiplies, the other three average.** §11.2 calls coherence "the decisive term";
multiplication makes that structural. An incoherent excursion earns no protection however smooth,
however persistent, however textbook its co-movement — a weighted sum would let three agreeable terms
outvote physics, which is how a sensor fault dressed as weather gets itself protected.

**TDD caught a defect that no aggregate number would have shown.** A test written before the code —
an opening row with no curvature yet must be unjudged — failed with `0.2 is None`. Polars'
`min_horizontal` ignores nulls, so the duration half of the persistence term was carrying rows whose
smoothness had **never been checked**: protection granted on unexamined evidence, in the direction
that hides faults. The fix separates "abstains" from "unknown" (ADR-0031 decision 3). Had the terms
been written first and tested after, the suite would have passed and the guard would have quietly
protected rows it had no evidence for.

**`λ` is chosen against a floor, not maximised**, because maximising EEPR alone has a trivial optimum:
full strength with a generous gate silences the detector and preserves everything. The floor is
retention of ungated recall, and the ungated baseline is reported beside the choice — §11.2 requires
both effects, and a guard that buys preservation with recall must be visible as such.

**Measured, after two corrections its own benchmark forced (ADR-0032).** The guard returned
`λ = 0` twice before it returned anything. Both diagnoses were run on `val`; `test` informed no design
decision at any point.

1. **The persistence term never checked that there was an excursion.** §11.2 says "**the excursion**
   lasts >= N intervals"; the implementation carried "lasts" and "smooth" and dropped the noun. Calm
   weather is maximally *plausible* — motionless is perfectly coherent, smooth and slow — so the gate
   read near-constant over every row and was fractionally *lower* inside the real-extreme windows than
   outside. Near-constant damping plus a re-chosen threshold is arithmetically a no-op. A defect
   against the roadmap's text, fixable without reference to any number, and **invisible to the unit
   tests because their fixtures never contained a calm station** — ADR-0029's fixture trap again.
2. **The operating point was being re-chosen per `λ`, which let the detector undo the guard.** An
   ablation row is a different detector and earns its own threshold (ADR-0030 decision 4); the guard
   is the *same* detector corrected *at* a threshold, and re-optimising F1 afterwards lowers the bar
   until everything the guard unflagged is flagged again. On `val` the re-chosen threshold fell by
   half as `λ` rose, and EEPR fell with it. **This correction was the human's call, not the
   agent's** — it was found by investigating a disappointing number and it improves the headline,
   which is exactly the pattern ADR-0030 forbids, so the evidence and three options were put to a
   human, who chose to hold the point and leave the recall floor untouched.

**What the row says.** On the **learned** fusion the guard earns its place at `λ = 0.35`: a
substantially lower false-alarm rate, higher precision and higher extreme preservation, bought with a
small loss of recall and event detection, F1 essentially unchanged. On the **fixed weights** it cannot
be applied at all — all twenty positive candidates break the recall floor and are refused. That is a
negative result reported as one, and it agrees with ADR-0030's finding that the blueprint vector is
mispriced.

**One hypothesis is recorded because it was wrong.** The second `λ = 0` was first explained as the
gate being too weak to push flagged extremes below the operating point. Checked rather than assumed,
it was false: 1242 of 1257 flagged extreme rows (fixed) and 185 of 217 (learned) were rescuable even
at `λ = 1`. The rows were always movable; the protocol was moving them back.

### P5 progress — the work arrived unlanded, and the gate was a stub

The fusion, the significance layer and the ablation runner were written in a previous session and left
**uncommitted, unlinted and unwired**: `make bench-ablation` still exited 1 with "not implemented until
P5", ADR-0030 was cited by two modules that had not been written, and this ledger said P5 had not
started. Three things followed from landing them:

1. **The files had never been linted**, because `pre-commit` only sees staged files and these were
   never staged. Twelve `RUF002` confusables (`σ`, `×`, `−` in docstrings) failed `ruff check` the
   moment they were. Committed code in this repo keeps docstrings ASCII (`sigma_r`, not `σ`); these now
   match. **An untracked file is outside every gate this repo has** — worth remembering before leaving
   work uncommitted at a session boundary.
2. **The ablation was pre-registered for `full` and `−B` only**, with the other four rows to be "added
   as they are run". They were all registered together instead, while no ablation number yet existed.
   A question set assembled after reading the first answer is not a pre-registration, and `−B` — the
   row ADR-0027 had already put in doubt — is precisely the one that would have looked chosen.
3. **`make`'s recipe continuations are mangled in this file.** `bench-baselines` and `bench-channels`
   both survive as single long lines whose backslashes were eaten, leaving stray tabs; harmless, since
   `make` sees one command. `bench-ablation` is written as a deliberate single line rather than
   reproducing the wart. Not repaired for the other two — out of task scope (CLAUDE.md, §21).

## Task checkboxes — §10.4, §10.5 / P4 Channels

Gate for the phase: `pytest backend/tests/unit/channels -q` plus each channel benchmarked
individually (§17.2). **Green and tagged `phase-4-green`.** Built in the order: the contract, the
runner, then A, D, E, B, C; the phase-end review's four fixes (ADR-0029) landed before the tag.

- [x] **The channel contract** (`engine/channels/base.py`). `ChannelOutput` refuses an out-of-range
      or NaN score at construction, so ADR-0006's "fusion is linear in five *bounded* scores" is
      enforced where it is produced rather than hoped for downstream. The `Channel` protocol is
      fitted-then-applied, because every normalisation reference is per-station and must come from
      clean data. Two shared normalisers, `saturate` and `rank_against`, written once and proven
      once. Decisions and the rejected clipping alternative in **ADR-0020**.
- [x] **Channel A — statistical** (`engine/channels/statistical.py`, §10.5). The modified z-score
      on 24 h and 168 h windows, Tukey's fence fitted on **clean** data, and the station
      climatology z — three views combined by maximum, as the three variables already are. It
      composes `features/rolling.py` and `features/context.py` rather than recomputing either, and
      raises on a missing column instead of quietly scoring on two views. Normalising scales are
      the clean 99.9th percentile floored at a published cutoff. **ADR-0021.**
- [x] **The per-channel benchmark runner** (`scripts/bench_channels.py`, `make bench-channels`,
      **exit 0**). The half of §17.2's P4 gate that is not `pytest`. Fits on `data/raw` (the
      un-injected record), selects each operating point on `val`, scores `test` — three suites,
      three jobs. Shared runner plumbing moved to `app/eval/harness.py` so both runners measure
      everything-that-is-not-the-detector identically; the move was verified byte-identical.
      **ADR-0022.**
- [x] **Channel D — thermodynamic coherence** (`engine/channels/coherence.py`, §10.4). The
      differentiator, and now the project's strongest measured result. Three views: the hard
      supersaturation violation at exactly 1.0, `|Δe|` against the clean 99.9th percentile, and
      robust Mahalanobis over `[ΔT, ΔP, ΔRH, Δe]` with `MinCovDet` fitted per station on clean data.
      Registered in `make bench-channels`, which **exits 0** over two channels. **ADR-0024.**
- [x] **Channel E — persistence/context** (`engine/channels/persistence.py`, §10.5). Four views:
      repetitions (`identical_run - 1`), variance collapse against the clean **low** tail,
      missing-run length, and CUSUM with its published `k = 0.5` / `h = 5`. Closes both fault types
      ADR-0024 measured Channel D blind to, and detects `COMMUNICATION`, which **no channel had ever
      detected**. §10.5's persistence/extreme ambiguity is held open *structurally* — no view reads
      any variable but its own. `make bench-channels` **exits 0** over three channels. **ADR-0026.**
- [x] **Channel B — Isolation Forest** (`engine/channels/isolation.py`, §10.5). Fitted on the clean
      feature matrix, `contamination` measured by Tukey's fence, `score_samples` ranked against the
      training-score distribution — `rank_against`'s first consumer. **It has not earned its place on
      the single-channel table**: worst FAR, lowest precision and lowest average precision of the
      four, leading only on `MULTIVARIATE`, which Channel D already covers. **That verdict belongs to
      §14.3's `−B` ablation at P5, not here.** `make bench-channels` **exits 0** over four channels.
      **ADR-0027.**
- [x] **Channel C — temporal residual** (`engine/channels/temporal.py`, §10.5). A LightGBM regressor
      per variable, reading only that variable's lags, its rolling statistics shifted back one
      hour, and the clock — nothing that contains the hour being predicted. **Cross-fitted** in four
      contiguous blocks with a look-back purge, because the fit and the suites cover the same years
      and a regressor fitted on both memorises the clean value of every row it scores. `σ_r` from
      out-of-fold residuals; `predict()` is public for §13. `make bench-channels` **exits 0** over
      **five** channels, A/B/D/E byte-identical to the four-channel run. **ADR-0028.**

### P4 progress — the phase-end review found four defects in earlier channels, all independently verified

§22's `engineering:code-review` is not installed; the built-in `code-review` skill was run at high
effort over `phase-3-green..HEAD` as the substitute. It reported four findings. **Each was re-measured
here before being accepted** — findings 1 and 2 on `data/raw/AWS-001`, finding 4 on the `val` suite
rather than by reopening sealed `test` data — and all four hold. **All four are resolved (ADR-0029)**:
Channel E's CUSUM now runs on AR(1)-whitened climatology residuals (the human chose this after the
first proposed design, CUSUM on raw climatology z, failed its clean-data check); the runner passes
`BENCHMARK_SEED` to every seeded channel; and the two false docstring claims are corrected.

**The re-measurement's two wrong expectations are the useful half.** Channel E's calibration-offset
detection nearly tripled — event-level detection rewards the step *onset* the whitened chart sees —
and its extreme-event preservation fell substantially, because real extremes have abrupt onsets too.
**The Channel E results recorded in the P4 progress entry for Channel E below describe the old
chart and are superseded**; the `−E` ablation at P5 prices the new trade. Channel C's numbers did not
move with its seed (LightGBM's defaults never consult it), and Channel B's moderate and severe bands
now tie, so B's severity ordering holds only weakly.

1. **High — Channel E's CUSUM view tracks the season, not faults** (`persistence.py`, `_cusum`). It
   standardises every value against the mean and standard deviation of the *entire* clean record, so
   months spent on one side of a four-year mean accumulate without bound: on the clean record the
   statistic sits far above `h` on nearly every row, the fitted scales are enormous, and Channel E's
   clean score is lifted to a seasonal floor set by this view. A half-sigma calibration offset — the
   step the view exists for — is invisible against it, and the value depends on where the scored
   frame begins. Neither ADR-0026 nor its flat, season-free test fixtures could show it: **the
   recurring fixture trap again, in a form the aperiodic-noise rule does not cover — a fixture with
   no season cannot reveal a seasonal defect.**
2. **Low — the 3-hour variance-collapse view never fires on real data.** Readings are rounded, so
   three identical hours are ordinary and the clean low tail of the 3-hour spread is exactly zero for
   all three variables, which silences that window by the channel's own documented rule. The code
   behaves as its `VariableReference` docstring says; the module docstring's claim that the window
   "catches a short freeze while it is still happening" is what is false.
3. **Low — the channel runner records a seed the channels never received.** Every `ChannelSpec`
   factory constructs its channel with defaults, so Channels B and C run at `random_state=0` while
   the results file and `config_hash` record `BENCHMARK_SEED` — which the ladder's Isolation Forest
   rung *does* use. Changing the recorded seed changes no channel number, which is a provenance
   defect by §14.6's own standard.
4. **Low — `RH > 100` does fire in the suites, contrary to Channel D's docstring and ADR-0024.** Every
   station's `val` suite has such rows, all inside labelled faults, overwhelmingly humidity
   `CALIBRATION_OFFSET` injections that FaultLab does not clamp at saturation. So Channel D's hard
   violation *does* contribute to its measured result, and the written claim that it contributes
   exactly zero is wrong. It also means some injected humidity faults are plain range violations
   Layer-0 QC would catch — a FaultLab realism question for the P9 benchmark discussion, since the
   sealed suites cannot be rebuilt.

### P4 progress — Channel C, three leaks designed out and one defect found by a mutation that survived

**Three leaks §10.5's sentence invites, each closed by an exact test rather than a statistical one.**
Same-hour inputs (the library's `≤ t` includes `t`): a row's prediction is asserted bit-identical
when its own value changes. Cross-variable inputs (§13.1 wants independent estimators): temperature's
prediction is asserted unmoved by two days of altered humidity. Memorisation (ADR-0022's fit source
covers the scored years): refit with one block's temperature shifted, and that block's predictions
are asserted **bit-identical** for all four blocks. Eleven mutations, each killed by its named test.

**The defect was found because a mutation survived, not because a test failed.** Removing the floor
under the scale broke nothing — the generator's fixture never let the floor bind. A bounded-noise
fixture built to force it then failed against the *unmutated* code, and the cause was upstream: rows
with only some of their lags were being scored, their residuals dominated the clean tail, and in
production they would have widened every station's scale and alarmed on the clean hours after every
gap. Now all six lags are required. The lesson generalises the recurring fixture trap: **a surviving
mutation is a test that cannot see its property, and the fix is a fixture where the property must
bind — which can expose a defect the old fixture was hiding.**

**Measured, against an expectation written before the output was read** (ADR-0028 scores all seven
points). C has the highest overall event detection rate of the five, is best on `SPIKE`, `DROP` and —
unpredicted — `MULTIVARIATE`, and beats Channel A on precision, F1, average precision and false-alarm
rate. It preserves almost none of the real extremes, as predicted: an extreme is not forecastable
from its own past. Wrong in the expectation: `DRIFT` is not a weakness (second only to A). **Channel B
now leads on no fault type**, which sharpens the `−B` ablation at P5.

**The `σ_r` finding the ledger asked to be reported, not re-sealed.** Channel C's out-of-fold `σ_r` is
looser than FaultLab's frozen seasonal-persistence `σ_r` on **every** station and variable. So the
suites do not flatter C by construction — faults are smaller in C's sigmas than their band names —
and this LightGBM is a *weaker one-step forecaster than seasonal persistence*. Not acted on: changing
the target after reading `test` is a forking path. Carried follow-up 15.

### P4 progress — Channel B answers its pre-registered question, and the answer is no

**The expectation was written here before the run, so it cannot be rationalised after.** The previous
Next action block said Channel B should overlap Channel A most and add least, and that the honest
question was not whether it beats anything but **whether it adds a fault type or severity band the
other three miss**. Measured: **it does not.** B has the worst false-alarm rate of the four — worse
than Channel A's — the lowest pointwise precision and the lowest average precision, and it destroys
real extreme weather much as A does, for the reason §4 predicts. It leads on exactly one fault type,
`MULTIVARIATE`, which Channel D already detects most of. Severity ordering holds. ADR-0027.

**That is a finding, not a verdict, and the distinction matters.** §14.3 says to cut a channel whose
ablation shows it contributes nothing — but **this is not an ablation.** A single-channel table
measures a channel alone; the `−B` ablation measures what removing it costs the *fusion*, and the two
differ whenever a channel's errors are decorrelated from the others'. Channel B is therefore recorded
as not having earned its place on the single-channel table, and the decision is deferred to §14.3's
ablation at P5, where it belongs. Deciding it here would be a shortcut in the opposite direction from
the usual one.

**§10.5 asked for something that provably cannot matter, and it was built anyway.** `contamination`
enters only through `offset_`, a constant shift, and **ranking is invariant under monotone
transformations** — so `s_B` cannot depend on it. Rather than quietly dropping the requirement, the
rate is measured (Tukey's fence, independent of the forest it configures), passed, recorded, and its
inertness is **proved by a test** running two forests at `0.001` and `0.4` with identical output. The
test exists so nobody spends an afternoon tuning a dial that is not connected to anything.

**Two more properties worth knowing before P5 weights this channel.** `s_B` **saturates** — an
Isolation Forest's score is bounded above, so `1e12` scores exactly what `1e6` scores and B can never
dominate the fusion the way D's hard supersaturation term deliberately does. And B needs a **long**
clean record: the climatology columns warm up over roughly four months, and on a shorter frame no row
is complete across the matrix, so `fit` raises rather than fitting a forest on nothing.

**The exactly-periodic fixture trap struck a third time.** ADR-0017 §4 recorded the first two. A
test frame repeating identically every day gives every climatology cell zero variance, which nulls
`climatology_z` on every row. The pattern is now stated explicitly rather than fixed case by case:
perfectly regular synthetic data annihilates any estimator that measures variation within a repeating
cell, so every fixture feeding a climatology, a residual scale or a covariance needs aperiodic noise.

### P4 progress — Channel E closes both of D's gaps, and finds a fault type nobody was detecting

**The two gaps ADR-0024 measured are closed.** Channel E has the best `FROZEN` and `MISSING`
detection rate of the three channels built, on `MISSING` against a channel that scores exactly zero
there. That was the task, and it is done. Numbers in `benchmarks/results/` (§14.6).

**The more valuable result was not the task.** **`COMMUNICATION` was being detected by nothing at
all** — Channels A and D both score exactly zero on it — and Channel E detects three quarters of
those events. An entire fault type had no detector anywhere in the system, and the fact was
invisible until a third channel was measured against the same suites. This is the argument for
benchmarking each channel as it lands rather than five at the end, arriving as evidence.

**Channel E also has the highest extreme-event preservation rate of the three, above Channel D's.**
Consistent rather than surprising: genuine extreme weather does not repeat a value exactly and does
not stop reporting, so persistence evidence is nearly orthogonal to real extremes. Its false-alarm
rate is second only to D's, and every severity ordering holds.

**Complementarity is now a table, not a claim.** Across the nine fault types the best detector is A
on five, D on one, E on three — and **no channel is best on a fault type another channel is best
on.** E scores zero on `MULTIVARIATE`, `NOISE` and `DROP`; D scores zero on `MISSING`; A scores zero
on `COMMUNICATION`. §11.1's choice to fuse five channels rather than pick one is now the only
reading the measurements permit.

**§10.5's ambiguity is held open by construction, not by good intentions.** Persistence raises
suspicion for drift and lowers it for genuine extremes, and §11.2's guard is what decides which.
So **no view in Channel E reads any variable other than the one it is scoring** — there is no path
by which cross-variable reasoning could enter. A test asserts it on the evidence terms and carries a
vacuity guard proving the other variables really did differ.

**One rule is deliberately inverted.** Everywhere else an unreadable observation scores `None`.
Here the absence *is* the evidence: the library nulls `identical_run` and `rollstd` through a
missing run, so the missing-run view is the only view in the whole channel set that can speak on
those rows. Silent-for-consistency would have made `MISSING` invisible to every channel.

**Two test defects, both mine, both the recurring species — and a third caught by inspection.** A
fixture held the rolling spread constant, making the clean low tail and the middle the same number,
so a test about that exact distinction could not exhibit it. Another claimed to isolate one view
while scoring a value that legitimately moved a second. Both failed loudly against correct code and
both fixtures were fixed rather than the assertions weakened. The third is the instructive one: the
non-resolution test originally **passed** while leaning on a degenerate reference, and was
strengthened only because it was checked rather than trusted. ADR-0026.

### P4 progress — Channel D vindicates §4, and its failures are as informative as its wins

**The project's central claim is now a measurement rather than an argument.** §4 says SkyGuard keeps
genuine extreme weather and rejects sensor failure that mimics it. Channel A measured how badly a
purely statistical channel does at that — it preserved almost none of the real extremes in the
holdout. **Channel D preserves the great majority of them**, at a false-alarm rate two orders of
magnitude below Channel A's, with far higher pointwise precision and average precision, and it
detects the `MULTIVARIATE` fault type — the one built to be invisible to every single-variable
check — better than Channel A does. Numbers live in `benchmarks/results/` (§14.6), not here.
Severity ordering holds: gross above severe above moderate above mild. **ADR-0024.**

**Where Channel D is worse is the more useful half of the result.** Its recall and overall event
detection rate are *below* Channel A's, and on `FROZEN` and `MISSING` it is close to blind. That is
the architecture being right, not a defect to tune away: **a frozen sensor emits deltas of exactly
zero, which is perfectly coherent**, and a missing one emits no deltas at all. A coherence detector
cannot see a fault that preserves coherence. This is the clearest evidence yet for why §11.1 fuses
five channels instead of picking one — A and D fail on *disjoint* fault types — and it is why
Channel E now comes next for a measured reason rather than an ordering preference.

**The violation §10.4 names cannot be observed in this codebase, and the channel says so.**
`Td > T` is what §10.4 asks for; written literally against the `dew_point` column it is a term that
can never fire, because `features/derive.py` clamps `td` to `t` below saturation and nulls the whole
derived block above it. So the channel tests `RH > 100` on the raw column — the same condition by
exact algebra, not an approximation — and a test asserts the property that forced the choice, so a
later "correction" back to the roadmap's wording fails loudly instead of silently disabling the term.
**That term also cannot fire anywhere in the FaultLab suites** (ADR-0015), so its measured
contribution to the benchmark is exactly zero and is reported as zero.

**Two constants, one derived and one deliberately absent.** The Mahalanobis floor is the 99.9th
percentile of chi-squared on four degrees of freedom, **computed by inverting the closed-form
survival function rather than copied from a table** — §1.1's rule about hardcoded expected values
applies to constants too. `|Δe|` gets *no* floor, because unlike Channel A's three dimensionless
views it is a physical magnitude with no published "interesting" cutoff, and inventing one would be
exactly the tuned number §1.1 forbids.

**A degenerate covariance is loud.** `MinCovDet` *warns* rather than raises on a rank-deficient
cloud, and that warning is the only signal its output is meaningless — so the channel turns warnings
into errors around the fit in production code, rather than trusting pytest's `filterwarnings = error`
to catch it, which would protect the tests and leave the runtime path bare. All three degenerate
paths drop the Mahalanobis view and log why; each is covered by its own test. Two lines remain
uncovered and both are genuinely unreachable defence — a non-finite distance from a fit whose input
was already filtered finite, and an `isinstance` fallback of the same class as Channel A's.

### P4 progress — the first measured channel result, and it contradicts its own ADR

**Channel A does not beat the rungs it overlaps, and that is recorded rather than tuned away.**
ADR-0021 argued that a clean-fitted fence and station-relative scales would give Channel A a
structural edge over the ladder's z-score and IQR rungs. Measured, it detects substantially more
events than either but at a materially worse false-alarm rate, and its average precision is not
better than the z-score rung's. Numbers live in `benchmarks/results/` (§14.6), not here.

**Channel A preserves almost none of the real extreme weather in the holdout**, landing in the same
"sensitive but destroys the real extremes" family as the rolling-MAD rung. This is the most useful
thing the run produced and it is not a disappointment: it is §4 and §10.4's central claim arriving
as a measurement rather than an assertion. Genuine extreme weather *is* statistically extreme, so no
purely statistical channel can separate it from a sensor fault however well fitted — nothing in
Channel A's three views asks whether T, P and RH stay thermodynamically coherent. Channel D and
§11.2's guard exist to close exactly that gap, and its size is now measured before the thing that
closes it is written.

**Every severity ordering still holds** — Channel A's event detection rate is ordered gross above
severe above moderate above mild, as all five ladder rungs were. A sixth independent detector
agreeing is further evidence the suites, labels and metrics are consistent with one another.

### P4 progress — a gapped station the whole of P3 never noticed

**One of the nine vendored stations is not on a regular hourly grid**; it is short of a complete
four-year record by a few dozen hours, and the FaultLab suites inherit the gap. `build_features`
refused it on the runner's first real run, which is the check working exactly as designed.

Why it surfaced only now says more about coverage than about the station: **the baseline ladder
never called `build_features` at all** — its rolling-MAD rung uses `add_rolling` directly and the
other four read raw columns — so a gapped station passed through the entire P3 benchmark without
complaint. Fixed by `on_regular_hourly_grid` in the harness, which makes an unreported hour an
explicit null row. The consequence for comparability is small, real, and recorded in ADR-0022 and in
the carried follow-ups below.

### P4 progress — two defects in Channel A, one in code and one in a test

**An all-null column crashed the channel.** A sensor dead for a whole frame gives polars' `Null`
dtype, on which `abs` is undefined, so Channel A **raised** on exactly the input it most needs to
survive. Real feature frames arrive Float64 and would never have shown it; the all-null fixture did.
Fixed by casting before arithmetic rather than special-casing the shape. ADR-0021.

**A test claimed to isolate one view and did not.** The composition test scored "a row whose only
evidence is the fence excess", but the fixture's default rolling median of 0.0 also gave that row a
robust z of about 135, which won the maximum — so the assertion compared the score against the wrong
term. This is the third test in the project to assert something its own fixture could not
demonstrate (ADR-0016 §3, ADR-0020), and the mildest: it failed loudly rather than passing
vacuously. The fixture now pins the median to the scored value, and the test asserts the robust view
is silent *before* asserting what the score equals.

**The contract survived its first consumer unchanged**, which is the question the previous task
deliberately left open: `fit`/`score` split cleanly, `saturate` and `combine_max` were used
unmodified, and `ChannelOutput`'s range check never fired in anger — the scores were in range
because the normaliser guarantees it.

### P4 progress — one defect, again in a test, and one duplication removed

**A test asserted a property that is true in the reals and false in floating point.** The
`saturate` test claimed `x/(x+scale) < 1` for every finite `x` and checked it at `1e300`, where
`x + scale == x` because the scale is far below the ULP, so the quotient is exactly one and
the test failed. The code was right. The property now sits at magnitudes evidence can reach, and the
float ceiling is pinned by its own test so nobody later "fixes" it into something that returns
1.0000000001 and breaks the range instead. Recorded in ADR-0020.

**`baselines.py`'s private `_combine` is gone**, replaced by the contract's `combine_max`, which
additionally raises on an empty input and on unequal lengths rather than misaligning rows. The
change was verified rather than asserted: `make bench-baselines` re-run afterwards produced a
`results` block byte-identical to the committed pre-refactor run.

## Task checkboxes — §15, §13.3 / P7 Backend service

Gate for the phase: §17.2's P7 row — `pytest tests/integration/api -q` **and** "Playwright smoke
passes against live backend". **Note the second half is not satisfiable inside P7**: there is no
frontend until P8, so the smoke test has nothing to drive. It is recorded here rather than quietly
dropped, and it is the one phase gate in this build that cannot close on its own phase's work. The
first half stands and is P7's real exit. **Resolved 2026-09-21 by human decision**: tag on the
first half and carry the smoke test into P8's ledger rather than hold the tag — see the phase
header. Do not cut the tag until the API is fully wired (P7.4c-2, P7.5, P7.6, P7.7).

**Carried out 2026-09-23.** The first half is met — `pytest backend/tests/integration/api -q`
**exit 0, 178 passed** — and the Playwright smoke is now **the first checkbox of P8's ledger**
below, which is what makes the transfer a move rather than a drop.

**9 of 9 — the phase is complete and tagged `phase-7-green`** (P7.2 split into 2a and 2b when the corrector turned out
to need fitted state of its own — see ADR-0051 §4; P7.4 split into 4a, 4b and 4c on the same
precedent — see ADR-0054). **The denominator was 8 and is 9**: the list below has carried nine
top-level checkboxes since P7.4 was split, and the total was never re-counted — the same drift that
made the header read "1 of 7", caught the same way, by counting the boxes rather than trusting the
sentence. Corrected here rather than quietly re-based, on the rule that corrected P6's "5 of 6". The order below is the dependency order, not §17.2's prose order:
nothing can replace a fixture until something can produce a verdict, and nothing can produce a
verdict until the fitted state is loadable. **The engine now produces the frozen payload end to
end, the schema to record it exists, and the request path can reach that schema**, so everything
remaining is plumbing rather than engine work.

- [x] **P7.1a — the model bundle** (`services/registry.py`), **ADR-0049**. `ModelBundle`,
      `save_bundle`, `load_bundle`, `runtime_environment`, `StaleBundleError`. The fit leaves the
      request path: fitted per-station channels are written once and loaded, rather than refitted on
      start or per request. **Pickle**, because only scikit-learn and LightGBM can faithfully write
      their own objects, and it is stdlib so no dependency is added (§1.1) — with the bill stated in
      the module docstring and at the call site, not discovered later. The **manifest sits outside
      the payload**, because its job is to be readable before anything is unpickled. A **library
      version skew raises rather than warns**: a pickle read under a different scikit-learn can
      reconstruct a *different detector* that still scores, still stays in `[0, 1]` and still passes
      every `ChannelOutput` check, at which point every number in `benchmarks/results/` has silently
      stopped describing what is running. Round-trip equality is asserted **exactly and per
      channel**, all five parametrised rather than one representative — A and E hold plain floats and
      would survive any encoding, so a representative would be representative of the easy case.
      **The "verified at network scale" claim below was true when written and was then broken by
      P7.2a without anything going red** — see the defect note under P7.2b. `backend/app/services`
      joins mypy's `files` on ADR-0017's precedent. Green at `5ad9c46`:
      `pytest -q` exits 0 at 1150 passed, `mypy --strict` clean over 43 files, ruff clean.
- [x] **P7.1b — the training runner** (`scripts/train_bundle.py`, `make train`), **ADR-0050**. It
      **composes the benchmarks' decisions rather than restating them**, which is the whole design:
      the failure to fear is not a runner that breaks but one that *succeeds* while fitting something
      subtly different from what every benchmark measured — a bundle that loads, types, scores,
      serves, and silently invalidates `benchmarks/results/` with no test going red. So the channel
      set and seeds come from `bench_channels.CHANNELS`, the fit calls `fit_channels` on
      `data/raw/`, the fusion is pooled `val` (ADR-0030), the threshold is chosen on the **ungated**
      score with `lambda` tuned at that fixed operating point (ADR-0032 — the runner *raises* if
      they disagree), and the calibrator is the **cross-fitted** one (ADR-0034), never
      `bench_calibration`'s in-sample control. Four `slow` integration tests pin exactly those four
      traps by re-deriving each expected object from the benchmark modules and asserting equality;
      the calibrator test first asserts the two calibrators *differ*, or it could not tell them
      apart. **Verified at network scale too**: a nine-station bundle built through `make train`'s
      command line and loaded back, and the `lambda` it chose independently is the one ADR-0032
      recorded. `models/` is ignored — a bundle is a build artefact carrying no information the repo
      does not already hold. Green: `pytest -q` exits 0 at 1154 passed, `mypy --strict` clean over
      43 files, ruff clean.
- [x] **P7.2a — the inference service, detection half** (`services/inference.py`), **ADR-0051**.
      The first composition of this engine in the **serving** direction. The order is fixed and
      each gate between the stages is honoured rather than assumed: the flag is read off the
      **damped** score at the bundle's **ungated** threshold (ADR-0032 — re-deriving it after
      damping ships a guard that does nothing while the logs say it is on), and **root cause and
      attribution run only on flagged rows** (ADR-0046 §4, which requires P7's wiring to *enforce*
      this). Unflagged rows carry no root cause at all — not `UNKNOWN`, which is an answer the tree
      can genuinely give. §11.3's narrative **stops refusing its assessment sentence**, which it has
      done since P5 for want of a root cause; caller-side, as ADR-0036 decision 2 anticipated.
      Two sub-decisions this forced, both new: **a fourth, commensurable scale for vapour pressure**
      (attribution had no caller until now, so nothing had had to say where it comes from) derived
      by ADR-0017's sealed estimator, with the runner **refusing to build** if the three measured
      ones stop reproducing the seal; and **a decomposition the frozen contract can hold** —
      Channel B's learned coefficient is negative, so §11.3's published formula can leave `[0, 1]`.
      The human chose normalised `|β·s|` (`fusion.learned_contributions`), with the lost sign
      carried by `fusion.opposing_channels` rather than discarded.
- [x] **P7.2b — the correction half, and the frozen `InferenceVerdict`** (`services/inference.py`
      `infer`, `train_bundle.fit_corrector`), **ADR-0052**. §13's state now travels in the bundle,
      derived by `bench_correction`'s own protocol rather than a shorter route: the regression per
      station per variable on the clean record (ADR-0048's *fitted* one), and the inverse-MSE
      weights, residual interval and §13.2 gate thresholds pooled across stations. **Filling the
      contract exposed four fields the mock had populated with plausible constants and no ADR had
      ever defined**, and each is now decided against a named wrong answer: `detection_confidence`
      is the share of channels that actually spoke — **not** a second copy of the calibrated
      probability, which is what §15.1's *example* shows and what §11.1's *rule* forbids (the
      divergence is recorded, rule over example); `GENUINE_EXTREME` means the guard actually
      **changed the row's outcome**, so most rows are `INDETERMINATE` rather than being told a calm
      afternoon was extreme; an unflagged row asserts nothing (`UNKNOWN`, no variable, zero
      confidence) because the contract will not let the gate be expressed by omission; and a row
      with nothing to decompose carries an **empty** contributions list rather than five equal bars.
      **One difference between the benchmarked and served configurations is recorded rather than
      discovered**: `bench_correction` hands the gate oracle health from the labels and calls its
      own figures an upper bound, while serving has no labels and measures §12.3's health from the
      window — so the gate will refuse more often in service than in the benchmark.

      **A defect this found, and how it hid.** `scales_for` (added in P7.2a) crashed the whole
      network fit on a **single** relative humidity of exactly zero. `physics.vapour_pressure`
      refuses that value correctly — §10.1 says an RH of exactly zero does not occur at the surface
      and classes it as *suspect* — and two of the nine vendored stations carry one such reading
      each. **Every test passed throughout**, because both test stations are among the seven that do
      not. It surfaced only when `make train` was re-run at network scale, which is the argument for
      re-running it after every change to the runner rather than trusting the two-station tests. The
      reading is now **skipped**, exactly as a null is, using §10.1's own bounds rather than a
      restated range; clamping or substituting would invent a reading, and `sigma_r` is what every
      injected magnitude in every sealed suite was multiplied by. A regression test carries the
      zero-humidity row.

      **A second defect, found the same way and worse.** The first wiring let §13 propose a
      correction for **every** row: on a real station's clean record it auto-corrected 1976 of 2000
      readings, on a station with two flagged rows. `bench_correction` masks the *labelled* cells and
      scores the corrector on those alone — it never asks for an estimate of a reading that arrived
      intact — so the serving path was not the benchmarked system. A cell is now eligible only when
      the reading is **absent**, **Layer-0 flagged it**, or **the row is flagged and §12.2 blamed
      that variable**. The same window now proposes one. Invisible to the suite because a correction
      on a clean row is a well-formed payload that validates and serves; it is only wrong in
      aggregate. Both tests and a real serve now cover it (ADR-0052 §6, §7).

      **Standing consequence, and it is not optional:** the two-station integration tests do not
      substitute for running `make train` and then serving a real window. Both belong to finishing
      any change to the runner or the service.
- [x] **P7.3 — persistence** (`db/records.py`, migration `0002`, `db/repositories/audit.py`),
      **ADR-0053**. Four tables — `inference_verdicts`, `alerts`, `sensor_health`, `feedback` —
      and §13.3's audit trail, queryable and exportable in both CSV and JSON.
      **The substance was a sentence in §13.3, not the four `CREATE TABLE`s**: *"A human override
      writes a `feedback` row; it does not edit history **either**."* Read literally, "either"
      widens ADR-0005's guarantee from the raw reading to everything that records what happened,
      so **all five** history tables — the four new ones and `corrections` — carry UPDATE and
      DELETE triggers, in both dialects, listed in a module constant so that adding a table
      without adding it there is visible rather than silent.
      **Two consequences it forced, both schema changes to tables declared at P0.**
      `corrections.human_decision` is **dropped**: a column that is NULL until a human reviews can
      only ever be filled by the UPDATE the rule forbids. And `alerts` is created **without**
      `acknowledged` or `human_decision`, which are **derived from the latest `feedback` row**
      instead — the current state is a question you ask of the history, not a second copy that
      must be kept in step. **The frozen contract does not move**: both fields are still on
      `AlertSummary`, and `make contract-verify` reports the live app matches `openapi.json`.
      §13.3's two missing columns are added — `raw_value`, **nullable** because a MISSING reading
      is corrected from absence and a zero there would be a fabrication, and `reason_text`, NOT
      NULL with a `server_default` that exists for the length of the migration and no longer.
      The verdict is stored as the **frozen payload and a dozen indexed columns**: the payload is
      the record and round-trips to an equal `InferenceVerdict`, the columns are its index, and a
      test asserts the two agree because two representations of one fact drift unless something
      checks. Uniqueness is `(observation_id, model_version)` — a replay is idempotent, a
      re-judgement under a new bundle is a new row beside the old one.
      **A defect this found, and it was a *passing* test.** After `reason_text` became NOT NULL,
      `test_schema_governance.py`'s orphan-correction check kept passing on the NOT NULL violation
      without ever reaching the foreign key it exists to test. A sibling test failed loudly and
      led to it; alone it would have sat green indefinitely, guarding nothing. The fix supplies the
      columns rather than relaxing them. **The lesson is narrow and worth keeping:** one failure in
      a shared fixture is a question about every test that uses it, not only the one that went red.
      `backend/app/db` joins mypy's `files` on ADR-0017's precedent, while the package was still
      clean and it cost nothing.
      Green: `pytest -q` exits 0 at 1205 passed, `mypy --strict` clean over 50 files, ruff check
      and format clean, `make contract-verify` and `make provenance` both clean.
- [x] **P7.4 — real endpoints**, complete. `fixtures.py` is **replaced, not extended**; the
      handler signatures are the frozen contract and their bodies are not. `make contract-verify`
      must stay green throughout, which is what stops the freeze eroding while the bodies change.
      Split into three on ADR-0051 §4's precedent, because one unit would have had to introduce
      process state, a write path, nine handler bodies, and the retirement of the premise the API
      suite is built on, all at once.

  - [x] **P7.4a — the database in the request path** (`main.create_app`, `services/runtime.py`,
        `api/deps.py`, `db/repositories/stations.py`, `scripts/seed_stations.py`, `make migrate`
        and `make seed`), **ADR-0054**. A lifespan opens the engine and loads the bundle **once**
        (ADR-0049: the fit leaves the request path, and so does the unpickle), a session
        dependency gives handlers one session per request, and the two system routes answer from
        reality. **This closes follow-up 18**, which was not a stale *status* but a stale
        *string*: readiness said `model_registry: no trained model until P3` four phases after
        P3, and nothing went red the whole time — a hardcoded status does not rot loudly, it
        keeps rendering and is believed. Readiness now counts stations rather than issuing
        `SELECT 1`, because `SELECT 1` is satisfied by an empty file and by a server whose
        migration never ran. **A missing bundle or a dead database does not stop start-up**: both
        are reported, because a process that exits cannot be asked what is wrong, and "no bundle"
        is the honest fresh-clone state P9's gate tests.
        **Two things worth carrying forward.** `app` must not import from `scripts` — the first
        attempt did, and mypy caught what would have been a container-start failure, so the
        repository now declares what it needs as a `Protocol` and the script supplies the rows.
        And **the frozen contract moved**: three lines, all `description` prose, no route or
        field, because FastAPI publishes docstrings and the old readiness text ("nothing is wired
        to it yet") had become false. Regenerated and recorded, as §15.1 requires.
        Green: `pytest -q` exits 0 at 1219 passed, `mypy --strict` clean over 52 files, ruff
        check and format clean, `make contract-verify` clean after regeneration, and
        `alembic upgrade head` + `make seed` verified against an empty scratch database — both
        migrations applied from nothing, nine stations landed, a second seed inserted none.

  - [x] **P7.4b — ingest** (`services/ingest.py`, `db/repositories/observations.py`,
        `db/repositories/verdicts.py`, `api/v1/observations.py`), **ADR-0055**. `POST /observations`
        stores the raw row, rebuilds the trailing window around it, calls `infer`, writes the
        verdict and raises the alert. **P7.3's tables have a caller**, and P7.4a's session
        dependency is used for a write.
        **The window question is answered by composing it, not by stating it.**
        `CONTEXT_HOURS = max(max(ROLLING_WINDOWS_HOURS), max(LAG_HOURS))` — 168 today, and it grows
        by itself if §10.3 deepens. A number written down here would have gone stale silently: the
        window would simply be too short, the affected features would come back null, every channel
        would still score, and the verdict would still look ordinary.
        **What it does with too little history is refuse, and that is the point of the unit.**
        `inference._verdict` maps a null score to `0.0` and `severity_for_score(0.0)` is `NORMAL`,
        so an unscorable row pushed through `infer` returns a well-formed payload asserting the
        reading is fine — indistinguishable from a row the detector examined and cleared, with
        nothing raising. **This is ADR-0054's stale string reached from the other side**, and the
        check therefore sits *before* `infer`, because afterwards the null has already become a
        number. Five refusals — too little history, **a window that reaches back but is too
        sparse**, a station the bundle has no fitted state for, a duplicate `(station, instant)`
        (TM-16, never an UPDATE), and an unknown station — each reported in `rejected` with a
        reason, **while the raw row is still stored**, since `IngestResponse` has no third state
        for "kept but not scored" and adding one would move the freeze. Those reasons begin with
        the words "stored, but not scored" for that reason.
        **The sparsity refusal is a defect this unit found in itself, by probe rather than by
        suite.** Guarding where the record *starts* is not guarding whether it contains anything:
        a station that reported once sixty days ago and then went quiet cleared the reach check by
        sixty days, and three reported hours in a 169-hour window came back
        `202 accepted=1 rejected=[] severity=NORMAL score=0.0013` — the exact payload the bullet
        above says must never be served. **The suite was green**, because every history test stored
        a contiguous record and varied only how far back it reached. The floor that closes it is
        §10.3's own `MINIMUM_WINDOW_COVERAGE` via `minimum_samples`, not a percentage
        invented here — and named rather than copied, so this ledger cannot drift from it, so it moves when §10.3 moves — decision 1's rule applied a second time. Row
        *presence* is counted and per-variable nullness never is: a reported hour with a dropped
        temperature is MISSING/COMMUNICATION signal, and counting it as absence would refuse
        exactly the faults detection is for.
        Alerts are raised by `score >= bundle.threshold`, the operating point ADR-0051 wired into
        serving, never by the severity band — every false-alarm number in `benchmarks/results/`
        describes the operating point. No bundle loaded is a **503**, not an empty 202.
        **The frozen contract moved by one `description` and nothing else.** The first cut renamed
        the handler `ingest` → `ingest_observations` for a local name collision, and
        `make contract-verify` caught that FastAPI derives `operationId` from the handler name:
        the method name every generated client gets, including P8's, would have been renamed for
        tidiness. The handler keeps its name, the service is imported as `ingest_rows`, and **the
        reason is recorded at the import** so the alias is not tidied away later. The docstring
        itself did move — it said the verdicts were "provisional until the engine exists" — which
        is ADR-0054's case exactly. Regenerated and recorded, as §15.1 requires.
        **One mock test was retired, and P7.4c will retire nine more.**
        `test_mock_server.py::test_ingest_returns_one_verdict_per_observation` described the Day-2
        echo for `AWS-042` and `AWS-011`; with a real handler and no bundle it answers 503 and
        failed as it should. Removed rather than adapted, **with the reason written where the test
        used to be** — the treatment `/api/v1/health` got in ADR-0054. The two refusals beside it
        stay: FastAPI validates the body before the handler, so they bound the real route all
        along. **This is the shape of P7.4c**: `fixtures.py` is replaced, not extended, and each
        route that becomes real retires the assertions describing its mock.

  - [x] **P7.4c — the read endpoints**, complete. Split when the station half turned out to
        be blocked on a table nothing writes — see the second bullet.

    - [x] **P7.4c-1 — the alert routes** (`db/repositories/alerts.py`, `api/v1/alerts.py`),
          **ADR-0056**. The list, its six filters, the XAI detail and the feedback route now read
          and write the real tables. **`acknowledged` and `human_decision` are derived on every
          read from the latest `feedback` row** (ADR-0053 §2) — not columns, and not able to
          become columns without the UPDATE §13.3 forbids. Both default on `AlertSummary`, so a
          handler that skips the join serves a well-formed alert saying nobody has looked at it;
          the join lives in one repository for that reason.
          **The tiebreaker was measured, not assumed.** SQLite's `CURRENT_TIMESTAMP` has
          one-second resolution, so two decisions on one alert in the same second tie — both rows
          came back stamped `2026-09-20 21:22:32` — and a tie broken by the planner means the
          operator sees whichever of two *opposing* verdicts came back first. Ordering adds `id`.
          **The tests for it passed before the fix**, so they were proven by mutating the query to
          `id ASC` and watching both go red. A test that cannot be made to fail is not evidence.
          **Feedback persists here rather than at P7.5**, which the P7.3 note below permits: the
          derivation ships in this unit, and one whose only input is a hand-inserted row is
          half-tested. P7.5 keeps its alerting half.
          The detail serves the **stored** verdict rather than re-scoring — §13.3 wants the record
          of what was decided. Three mock tests retired and two paths left the determinism list,
          each with the reason written where it was.
          Green: 15 tests in `test_alerts.py`, **each written before the code and watched to fail
          first**; contract moved by two `description` fields and no `operationId`.

    - [x] **P7.4c-2 — the station routes**, all five. History and network consistency are
          done (**ADR-0058**); list, detail and health remain.
          **History** (`observations.load_history`, `stations.get_station_history`) serves stored
          readings, downsamples to the requested interval while reporting the raw count, and
          carries the anomaly score off the **latest** verdict per observation. Its window ends at
          **the station's own latest reading, not at `now`** — the demo runs on vendored
          historical data (§3), so a wall-clock window renders an empty chart on a full database.
          A seeded station that never reported gets an empty series, not a 404.
          **`expected` is left empty rather than filled with something plausible.** The mock
          emitted a generated curve and every chart drawn against it showed the system tracking
          its own prediction to within 0.3 °C forever. A dense `expected` needs the temporal
          forecast persisted — the same gap as health, closed by the same work.
          **Network consistency** was ignoring the variable it was asked about: it read
          `fixtures.NETWORK_TEMPERATURES` whatever `?variable=` said and echoed the label back, so
          a pressure request returned temperatures around 30 in a field read as hPa. Nothing
          raised — both are floats. It now selects its column through a fixed mapping and takes
          readings at **one instant**, never a tolerance window (ADR-0008).
          `test_network_consistency.py` was **adapted, not retired**: ADR-0008's rules still hold,
          only their data source moved.
          Green: 9 tests in `test_station_routes.py`, each written before the code and watched to
          fail first, plus 10 carried unchanged.

    - [x] **P7.4c-2 remainder — list, detail and health.** The three surfaces that need §12.3's
          health: Retires the rest of `fixtures.py` and, with it, the
          Day-2 station handles (`AWS-042` and friends) the mock invented and the vendored network
          (`AWS-001`…`AWS-009`) does not contain.
          **Blocked on a gap P7.4c-1 found, and on a decision only a human can take** (ADR-0056
          §7). Nothing writes `sensor_health`: P7.3 built the table, ingest writes verdicts and
          alerts, and `inference._health_for` computes §12.3's health and then throws away
          everything except the number — `engine.health.assess` returns a whole `HealthReport`
          whose fields map almost exactly onto the table's columns. So `StationSummary.health`,
          `StationDetail.health_by_variable` and all of `/stations/{id}/health` have no source.
          **The contract half of that blocker is resolved — ADR-0057, applied 2026-09-21.**
          `VariableHealth.degradation_risk` was a float in [0, 1]; it is now the three-level
          `DegradationRisk` enum, declared in `schemas/common.py` and imported by
          `engine/health.py` so one definition stands behind the field, the column's CHECK
          constraint and §12.3. Mapping the levels onto floats was rejected as fake precision on a
          surface (§14.6). **This is the first *type* change to the frozen contract and it is
          breaking for generated clients** — `number` became a `$ref` to a string enum.
          **The write path is closed — ADR-0059, 2026-09-21.** `inference.infer_window`
          returns the `HealthReport` per variable beside the verdicts (`infer` delegates and is
          unchanged), and ingest writes one `sensor_health` row per variable per scored window
          through `repositories/health.py`, stamped at the batch's latest reading and only after
          every refusal — so **no rows means never assessed**. The slope is scaled from per hour
          to per day, an unfitted slope is null across all four drift columns, and health is
          floored. Green: 5 unit tests in `test_health_records.py`, 3 in
          `test_inference_service.py`, 3 in `test_ingest.py`.
          **The list is real — ADR-0060, a human decision.** `StationSummary.status`, `.health`
          and `.trust` are **nullable, null meaning never assessed** (breaking for generated
          clients; the contract was regenerated). Health is the **worst** variable's latest
          `sensor_health` point; status and trust come off the latest verdict. Read by
          `repositories/station_summaries.py`; 6 tests in `test_station_list.py`, 2 in
          `test_station_schemas.py`. `/api/v1/stations` left the mock-determinism test.
          **Detail and health are real — ADR-0061, four human decisions.**
          `StationDetail.pressure_reference` (null: never reported) and
          `DigitalTwinProfile.observations_used` (null: the bundle does not record its fit size)
          became **nullable** — breaking for generated clients, contract regenerated. The health
          series is the **7 days ending at the station's latest point** (`SERIES_WINDOW`); a
          maintenance recommendation names each variable at **HIGH** risk and is null otherwise
          (`api/v1/station_views.py`). Never assessed is 200 with empty `current`/`series`;
          unknown is 404 against the registry. 10 tests in `test_station_detail_health.py`, 2 in
          `test_station_schemas.py`. `fixtures.station_detail` deleted; `STATIONS_BY_ID` stays
          for FaultLab (P7.6). **Follow-up:** record each twin's fit size in the bundle so
          `observations_used` can be filled (a training-runner change and a retrain).
          Not yet stored,
          and recorded in ADR-0059 §4 so neither is taken for a decision: the outlook's interval
          (no column; §20.1 needs it the moment a surface shows time-to-threshold) and the
          temporal forecast behind history's `expected`.
- [x] **P7.5 — alerting and the feedback loop.** `POST /alerts/{id}/feedback` writes a `feedback`
      row; it does not edit history either (§13.3). **The feedback half shipped with P7.4c-1
      (ADR-0056); the alerting half is ADR-0062, three human decisions.** One alert per fault
      **episode per faulty variable** — a flag on a variable with an open alert extends it; an
      alert **closes after `CLEAN_VERDICTS_TO_CLOSE` consecutive verdicts** at the station with no
      flag on its variable (counted in verdicts, never wall hours; a relapse restarts the count; a
      flag after closure is a new alert). Closure is a row in the new append-only
      `alert_closures` table (migration `0003`), never an UPDATE; `AlertSummary.closed_at` and
      `GET /alerts?status=open|closed` are derived from it — **additive** contract changes only.
      `services/alerting.py` owns the rule; ingest now alerts in **observed** order. Detection is
      unchanged: FAR stays a per-flag number, and **an alert count is not a FAR**.
      Green: 14 tests in `test_alert_lifecycle.py`, 1 in `test_ingest.py` (a batch sent
      newest-first). **Known limit, recorded not decided:** an alert shows its episode's *opening*
      severity; surfacing the worst severity in an episode is a read-side follow-up.
- [x] **P7.6 — stream simulator, WebSocket, and the FaultLab inject button** (§19's demo path),
      **3 of 3, complete**. **Split by the human into three commits**; also decided: the simulator runs
      **in-process, config-gated** (off by default and in tests), and `POST /faultlab/inject`
      with no stream running is **refused with 409**.
  - [x] **P7.6a — the live hub and the real `/ws/live`** (`services/live.py`, `api/v1/ws.py`,
        `schemas/live.py`), **ADR-0063**. One hub per process on the `Runtime`; ingest publishes
        **after commit** (`publish_outcome`) — verdicts in observed order, then each alert raised
        *or closed*, re-read so `closed_at` is on the frame. Bounded per-client queues drop the
        **oldest** frame and the per-connection `sequence` shows the gap. The subscription is
        released in a `finally` — §16.1's "client disconnects mid-stream: server survives, no
        leak" is now automated. A refused reading broadcasts nothing. `apply_alerting` returns an
        `AlertingOutcome`. Green: 7 tests in `test_live.py`, 3 in `test_ingest.py`, 1 in
        `test_alert_lifecycle.py`; contract unchanged.
  - [x] **P7.6b — the stream simulator** (`services/stream.py`, `SKYGUARD_SIMULATOR_*` settings,
        the lifespan in `main.py`), **ADR-0064**. Replays one station's Parquet — the committed
        `data/demo/` year by default — through `ingest` and `publish_outcome`, recorded timestamps
        kept. Backfills `CONTEXT_HOURS` unscored first; resumes after what is stored; stops at the
        end of its file. Not started without a bundle able to score its station (reason logged);
        a mid-stream failure stops it and is logged. `Runtime.stream` is the simulator or None.
        Green: 14 tests in `test_stream.py`. **Known limit:** the backend image ships no
        `data/demo/`, bundle or station seed, so the stream runs locally, not yet under
        `docker compose up` — P9.
  - [x] **P7.6c — FaultLab inject into the running stream** (`api/v1/faultlab.py`,
        `StreamSimulator.inject`), **ADR-0065**. Faults the readings not yet sent, from the next
        one on, with §9.1's injectors sized by the bundle's `sigma_r`; the faulted readings go
        through ingest like any other. 404 for a station not in the registry
        (`fixtures.STATIONS_BY_ID` deleted); 409 for no stream running, another station's
        stream, or none left. A calibration offset acks `ends_at: null`. The Day-2
        `test_faultlab_inject_is_replayable_by_seed` (202 with no stream) is replaced by a seed
        test on the faulted readings. Contract: route **description** regenerated only.
        Green: 11 tests in `test_faultlab_inject.py`.
        **Scenario listing (ADR-0066, human: "include every scenario"):** `GET
        /faultlab/scenarios` serves `scenarios.yaml` — all nine fault types — and
        `fixtures.SCENARIOS` is deleted. None is sealed (sealing is per *suite*, §9.3); the Day-2
        "some are sealed" test is replaced accordingly. Contract unchanged. **Known limit:** the
        image ships no `benchmarks/scenarios/`, same P9 gap as `data/demo/`.
- [x] **P7.7 — §22's phase-end code review**, the gate and the tag. **ADR-0067.**
      *(Continues below; P8's ledger opens after this phase's closing notes.)*
  - [x] **The carried-in split is done.** `services/inference.py` had reached 803 lines, twice §8's
        400-line ceiling. It is now the package `services/inference/`, split by responsibility as
        ADR-0059 §5 required rather than by size: `scoring` (the detection path), `correction`
        (§13's ensemble and the §12.3 health its gate reads), `verdict` (the only place the
        internal answer meets the frozen contract), `parts` (the leaf helpers that know about
        none of it) and `__init__` (the composition and the public surface). A package rather
        than sibling modules so **no caller moved** — `detect`, `infer` and `infer_window` are
        still imported from `app.services.inference`. Largest module is now 312 lines. Four
        helpers that now cross a module boundary lost their leading underscore, since an
        underscore on a name another module calls is a lie about where it is used; nothing else
        changed. **`make ci-python` — exit 0, 1337 passed**, provenance clean, `contract-verify`
        matching (1.0.0) — the contract is untouched, which is the check that this was a move and
        not a redesign.
  - [x] **§22's phase-end review is done, and every finding is dispositioned (ADR-0067).** Five
        over ~3,900 lines of `services/`, `api/v1/` and `db/repositories/`. §1.1's stub scan is
        clean. **Two fixed before the tag**, on the P4/P6 precedent (ADR-0029, ADR-0048):
        - **`injection_id` did not identify an injection.** The cursor does not move until the
          stream steps, so two injections fired between steps shared a `starts_at` and — with no
          seed supplied — a seed; a temperature SPIKE and a pressure DRIFT came back as one
          string. Reproduced by a test written first and watched failing, then fixed with a
          per-stream `ordinal`.
        - **The `reporting` query parameter is removed and the contract regenerated.** It let any
          caller make the network-consistency panel under-report coverage, published in the
          frozen contract. **Breaking contract move, the third in P7** (after ADR-0060, ADR-0061),
          taken by the human. The three tests now build a thin network by writing one.
        - **`api/v1/fixtures.py` is evicted to `backend/tests/integration/api/canonical_fixtures.py`**
          — 273 lines of invented rows that no application module had imported since P7.6c but
          that still shipped in the image.
        **One withdrawn:** readiness returning its reason is a decision `services/runtime.py`
        already argues for, and the API is unauthenticated by design (§3); it is a P9 deployment
        note, not a defect. **One carried to P8:** `GET /alerts` is unbounded and bounding it
        needs a fourth contract move, which belongs with the frontend that will page it.
  - [x] **The gate and the tag.** `pytest backend/tests/integration/api -q` — **exit 0, 178
        passed**, at the tree this ledger commit closes. `make ci-python` — **exit 0, 1338
        passed**, ruff and `ruff format --check` clean, `mypy` clean, provenance 10 files clean,
        `contract-verify` matching at 1.0.0 against the **regenerated** contract. Tagged
        `phase-7-green`. The Playwright half is transferred to P8's ledger, not dropped.

**Two notes carried into this phase from the API's own author, still binding.** `/health` (liveness,
unversioned, used by the compose healthcheck) and `/api/v1/health` (readiness, frozen) are different
routes that must keep answering differently — readiness currently reports `ready: false` truthfully,
and its `model_registry` dependency is the first thing P7.1b makes answerable. Do not collapse them.

## Task checkboxes — §15.2, §19 / P8 Frontend

Gate for the phase: §17.2's P8 row, **plus the half of P7's gate that P7 could not discharge**.

**The design is specified in `docs/P8_FRONTEND_SPEC.md`** (2026-09-23), brainstormed with the
human. It fixes the India-only free-panning canvas with a luminance-only proximity reveal, the
motion boundary (chrome springs, telemetry snaps, anomalies get emphasis in weight not light),
bento layout C, the client-owned data spine, and the cold open in place of a landing page.

**The palette followed §15.4 only after a reversal, and the reversal is the point.** A first draft
deliberately diverged — dark base, cyan→violet chrome, glass and glow — and the human approved
mockups built on it. On review they **withdrew it and chose §15.4**: muted instrument panel, no
gradient chrome, no glass, no bloom, elevation by value and rule weight. An Apple
"midnight-endurance-instrument" reference is adopted as the token system with four recorded
carve-outs (spacing scale not adopted; its vivid green not adopted, because our green already
means healthy; blue becomes the single accent; light tiles dropped). **Fonts are self-hosted, never
CDN-fetched** — §3's no-network rule applies to type exactly as it does to map tiles.

**One item blocks the first feature commit**: an officially-approved India boundary file, vendored
offline with a manifest entry. The human authorised sourcing it; it is P8.1's first task. *(The
§15.4 ADR an earlier draft required is gone — there is no longer a divergence to record.)*

**`AWS-042` is a documentation placeholder, not an error — ADR-0068, and the agent was wrong
first.** The spec's first draft called §19's `AWS-042` a factual mistake and proposed editing
ROADMAP; the human refused, and re-examination proved them right. The handle appears in **eight**
places and seven are plainly illustrative — `units.py`'s identifier-format docstring, the frozen
contract's `station_id` parameter description, `attribution.py`'s narrative, `generator.py`'s CLI
example and its §6.4 twin, §12.2, and §15.1's worked payload. It is this project's `foo`. **ROADMAP
is not edited**; P8 *binds* the placeholder to `AWS-001` in one named constant plus a demo-notes
line. **The agent's own earlier proposal — vendoring a real tenth station as `AWS-042` — was the
dangerous one**: it would have changed `data/MANIFEST.json` and therefore the dataset manifest hash
in every benchmark provenance block, breaking the since-P3 property that every measured number has
been reproduced at a later commit. Check whether a token is used illustratively before calling a
roadmap statement an error.

**Docker's deadline, asked for explicitly and answered in spec §12:** hard deadline is the P8→P9
boundary, because §17.2's P9 promises a literal `docker compose up --build` and `make ci` cannot
exit 0 without an engine — the one thing still keeping P0 untagged. The **sharper trigger is the
commit that creates `frontend/package.json`**: the self-removing profile gate fires there, and
`frontend/Dockerfile` has never built anything, so that commit is the first time it can be
exercised. Flag it to the human when it arrives.

- [x] **The Playwright smoke test against the live backend — transferred from P7's gate, not
      dropped.** §17.2 names it in P7's row, but no frontend existed there to drive; the human
      decided on 2026-09-21 that P7 tags on its first half and the smoke moves here, and this
      checkbox is that move. It is written down before any P8 feature so the obligation cannot
      be lost between phases. **P7 must not be read as having met it** — the phase header and
      the P7 gate note both say which half was met. **Discharged at P8.2 task 8 (ADR-0079):
      `make frontend-smoke` exit 0** — Playwright starts a fresh, migrated, seeded SQLite
      backend with the stream simulator on and the production frontend, and the Command Centre
      shows nine stations, the socket live, AWS-001 assessed by the real pipeline and AWS-008
      "never assessed". **Proved able to fail**: with the backend left out
      (`SMOKE_WITHOUT_BACKEND=1`) it exits 1, expected 9 rows, received 0.
- [ ] **`GET /alerts` is unbounded** (ADR-0067 §4). `list_alerts` filters in the database and
      then returns every matching row; the frozen contract carries no `limit` or `offset`.
      Bounding it is a **fourth breaking contract move** and belongs with the page that will do
      the paging. The alert stream is the one table that grows with every flagged reading at
      every station, so this is the route that degrades first under a flapping sensor.
      **Carried to P9 explicitly, not dropped (2026-09-24):** no P8 page pages — the alert
      stream reads the whole list at nine stations and reconciles it every five seconds — so
      there was no page to own the contract move. It moves with the P9 hardening pass, where a
      long demo run is exactly when the table grows.
- [x] **Remove the frontend compose profile** and the guard in `make docker-build` that fires
      when `frontend/package.json` appears (P0 §0.5 task 7, note 2). That gate is self-removing
      by design: it **exits 1** the moment a frontend application exists while `profiles:` is
      still in `docker-compose.yml`, because §17.2's P9 promises a literal
      `docker compose up --build` and a profile-gated service is silently not part of it. Expect
      it to fire on the first commit that adds `package.json`; it is doing its job.
      `frontend/Dockerfile`'s header states the two preconditions to satisfy first: `output:
      "standalone"` in the Next config, and a `public/` directory that exists. **Done at P8.1
      task 8 (ADR-0075)**: the profile and the guard are gone, `frontend/.dockerignore` keeps the
      host's native `node_modules` out of the image, `make docker-build` exits 0 building both
      images, and `docker compose up --wait` brings `db`, `backend` and `frontend` up healthy.
- [x] **Generate the client types from `contracts/openapi.json`** (§8, ADR-0010) —
      never hand-write the client types. **Regenerate against the current contract**: P7 made
      three breaking moves (ADR-0060, ADR-0061, ADR-0067), so a client generated before them is
      wrong in five nullable fields and one removed query parameter. **Done at P8.1 task 3
      (ADR-0070)**, generated after all three moves, at `frontend/src/lib/api/generated.ts` (the
      plan's path; the `src/types/api.ts` this line first named was never created).
      `make frontend-contract-verify`, now a `ci` prerequisite, fails when the tracked client
      and the contract disagree, so the next contract move cannot skip the frontend.
- [x] **Render null as "no data", never as a default.** ADR-0060's rule, which the whole read
      surface now depends on: a station nothing has assessed has null status, health and trust,
      and an empty `health_by_variable` or `current` map means "never assessed". A zero, a dash
      rendered as 0, or a green dot would undo the work P7.4c did to stop the API inventing
      answers. **The primitive landed at P8.1 task 5 (ADR-0072)**: `components/state/Figure.tsx`
      renders null as "never assessed" and zero as zero, and `StateDot` never shows a state by
      colour alone; six Vitest tests run inside `make frontend-lint`. **Closed at P8.3
      (ADR-0080)**: all five pages format figures through it; unassessed stations read "never
      assessed" in the grid, on the map, in the counts, on Station Detail and on Sensor Health,
      each with a test, and charts break at a missing reading rather than drawing it at zero.
- [x] **ADR-0008's network-consistency panel must not read as evidence.** It is a
      presentation-layer view: not spatial interpolation, not a sixth evidence channel, and it
      never fed the fusion. Below `minimum_stations` the panel says "insufficient network
      coverage" and shows *who reported* without a z-score — withholding the number is not the
      same as withholding the data. **Done at P8.3 task 3**: `components/station/NetworkPanel.tsx`
      states it never feeds the verdict, and below the minimum lists who reported with no
      z-score, asserted by test.
- [x] **§15.3's live-chart risk.** Recharts re-renders the whole SVG per tick and the socket can
      deliver a frame per ingested reading. The mitigation is client-side — cap the window,
      throttle to ~4 Hz, memoise — and `LiveFrame.kind` exists so a client can cheaply drop
      frame types it is not rendering. `LiveFrame.sequence` is per subscription and **skips on
      drop**: a gap is the server telling this client it fell behind, and it should be shown,
      not smoothed over. **Two of the three mitigations landed at P8.1 task 6 (ADR-0073)**: the
      window is capped in `lib/live/buffer.ts` and gaps are counted in `lib/live/store.ts`. The
      ~4 Hz throttle and memoisation belong to the chart itself, so this box stays open until
      P8.2 draws one. **Closed at P8.3 (ADR-0080), by removing the risk rather than throttling
      it**: there is no chart library, and no chart re-renders per socket frame. Charts are
      hand-written SVG over memoised series that refresh on a 5 s read; station rows refresh on
      a 1 s throttle (ADR-0077); the only per-frame renders are the alert list and the gap count.

## Next action

**Current (2026-09-25): P9 is open, 2 of 9.** P9.0 is done (ADR-0083) and the isolated-offset
measure is pre-registered, built and run (ADR-0084, ADR-0085). The human chose (2026-09-25) not to change
the model before the sealed run; the offset weakness is reported as a limitation. **The three
independent items are done; next is the sealed run.**

*(Previous:)* **Current (2026-09-24): P8 · Frontend is COMPLETE and tagged `phase-8-green`** — `make ci` exit 0
at `5324564` (1359 pytest, 110 Vitest, contract checks, `next build`, both Docker images) and
`make frontend-smoke` exit 0. §22's accessibility review (ADR-0081) and phase-end code review
(ADR-0082, four findings, all fixed) are done. **Next is P9.** Carried into it explicitly: bounding
`GET /alerts`, and the open `docs/BLOCKERS.md` entry on live detection, which needs the human.

*(How P8 got there:)* **P8.1 (the foundation) and P8.2 (the
Command Centre, `docs/plans/2026-09-24-p8-2-command-centre.md`, 8 of 8 tasks) are done**, and
with P8.2 **P7's transferred Playwright smoke is discharged** (`make frontend-smoke` exit 0,
ADR-0079). The Command Centre has the offline network map, the counts, the live alert stream,
the station grid and the cold open (ADR-0076 to ADR-0079). **The India boundary is deferred by
the human's decision** (ADR-0078): the Survey of India portal is down and nothing else is
approved, so the map draws no national outline and says so. **P8.3 is done too — all five §15.2
pages exist, and §17.2's P8 gate is met**: `npm run build` exit 0 and `make frontend-smoke` exit 0
over two specs, the second being **inject → alert → XAI** through FaultLab (ADR-0080).

**The tag does not settle the backend finding, which needs the human**: live detection misses fault types the P5 benchmark
catches (a gross calibration offset raised nothing; spikes score far below the operating point),
alerts can carry severity NORMAL, and attribution named the wrong variable — `docs/BLOCKERS.md`,
2026-09-24. Nothing in the model or thresholds was changed. `GET /alerts` remains unbounded
(carried; no page needs paging at nine stations).

*(Previous: P8.1 — scaffold, generated client, tokens, `<Figure>`, live spine, shared read cache,
frontend image; ADR-0069 to ADR-0075. The Docker engine runs and P0 is tagged `phase-0-green`.)*

*(Previous: P7 is COMPLETE — 9 of 9, tagged `phase-7-green`.)*

P7.7 closed the phase with three pieces of work. The **carried-in split** (ADR-0059 §5):
`services/inference.py`, 803 lines against §8's 400-line ceiling, is now the package
`services/inference/` — `scoring`, `correction`, `verdict`, `parts`, and the composition in
`__init__` — with the import path unchanged, so no caller moved. **§22's phase-end review**
(ADR-0067) over ~3,900 lines: five findings, of which a colliding `injection_id` and the
`reporting` under-reporting hook were **fixed before the tag**, `api/v1/fixtures.py` was
**evicted from the production package** to the tests that are its only callers, the readiness
finding was **withdrawn** as arguing against a documented decision, and unbounded `GET /alerts`
is **carried to P8**. Then **the gate**: `pytest backend/tests/integration/api -q` exit 0, 178
passed; `make ci-python` exit 0, 1338 passed.

**Three contract moves happened in P7, all breaking for generated clients** — ADR-0060 and
ADR-0061 made five fields nullable, and **ADR-0067 removed the `reporting` query parameter from
`/stations/network-consistency`**. Anyone generating a client from `contracts/openapi.json` must
regenerate. The grid must render null as "no data".

**P9 packaging must ship `data/demo/`, a bundle, the station seed and `benchmarks/scenarios/` in
the image.**

**Next is P8 · Frontend**, whose first checkbox is the Playwright smoke P7's gate could not
discharge.

*The paragraphs below are the P7.4c record, kept as history; their "next" pointers are done.*

**Current (2026-09-21): P7 is under way — 5 of 9, with P7.4 at 2 of 3. The bundle (ADR-0049), the
training runner (ADR-0050), both halves of the inference service (ADR-0051, ADR-0052), persistence
(ADR-0053), the database in the request path (ADR-0054) and now ingest (ADR-0055) are green. A
reading posted to `POST /observations` becomes a stored row, a scored window, a persisted verdict
and — above the operating point — an alert. P7.3's tables have a caller.**

**P7.4c-1 (the alert routes, ADR-0056) is done.** The immediate next unit is **P7.4c-2, the
station routes** — list, detail, history, health, and network consistency over real same-timestamp
readings — which retires the rest of `fixtures.py` and the Day-2 station handles with it.

**The contract question that blocked it is answered (ADR-0057): the field is the enum.** What is
still missing is the *data*, not the shape — nothing writes `sensor_health`, and
`inference._health_for` computes §12.3's health only to discard everything except the number while
`engine.health.assess` returns a whole `HealthReport` whose fields map onto the table's columns.
Persisting that report is the first unit of P7.4c-2.

**Update: `HealthReport` is persisted (ADR-0059) and the station list is real (ADR-0060).** Next
is **the detail route**, then the health route. Both inherit ADR-0060's rule: a station with no
`sensor_health` rows is "never assessed" and must not be answered with a default. Watch for the
same question on `StationDetail.health_by_variable` (an empty map is already expressible) and on
`StationHealth.current` (also a map; an empty one says "never assessed" without a contract change).

**History and network consistency went first** on that basis and are done (**ADR-0058**). What
remains of P7.4c-2 is **the station list, the detail route and the health route** — the three
surfaces that need §12.3's health — and the first unit of that work is **persisting
`HealthReport`**, not writing a handler. `engine.health.assess` already produces every field
`sensor_health` has a column for; `inference._health_for` throws all but the number away. Closing
that also gives history a dense `expected`, which is currently left empty for the same reason.

**What P7.4c inherits from P7.4b, and should not re-litigate.** Ingest already settled the
window question — `CONTEXT_HOURS` is composed from the feature library, not written down — and
already settled what happens when the record is too short: refuse, say so, store the row anyway.
A read endpoint serving history has the mirror-image version of the same problem and the same
answer: **a gap in the record is reported, never interpolated into a continuous-looking series.**

**The trap P7.4c has that P7.4b did not.** Ingest's refusals are visible — a client sees the
`rejected` list. A read endpoint's failure mode is an empty or partial list that looks like a
quiet, successful answer: no stations, no alerts, a history with holes. `fixtures.py` currently
guarantees every one of those routes returns something plausible, so **the retirement of the
fixture is the moment each route stops being able to fake an answer**, and every one of them needs
a test that distinguishes "nothing to report" from "did not look".

**Two things carried from P7.3, still binding.**

1. **`acknowledged` and `human_decision` on `AlertSummary` must be computed from the latest
   `feedback` row** (ADR-0053 §2). They are not columns and cannot become columns without
   reintroducing the UPDATE §13.3 forbids. The contract still carries both, so a handler that
   forgets to derive them returns a default rather than failing — worth a test that pins an
   acknowledged alert to a feedback row that exists. This lands with P7.4c or P7.5.
2. **Raw is append-only** (ADR-0005). Ingest writes observations and never revises one, so a
   re-sent reading is a duplicate to be rejected on `uq_observations_station_time` (TM-16), not an
   update.

**One new gap, opened deliberately by P7.4a and recorded rather than left implicit.**
`GET /models/status` serves an **empty** `metrics` list. §14.6 admits a metric onto a surface only
as a programmatic copy from a named `benchmarks/results/*.json`, and which run is *the published
one* has never been decided — the directory holds several per benchmark. §15.1 asks this route for
a "metric snapshot", so the gap is real. It wants a deliberate choice of published run (and
probably a `make bench-report` output to point at), not a plausible number picked here. **Owner:
ML Core + whoever owns the deck. Due: with §14.6's generated-numbers pass, before P10.**

Two standing rules for whoever writes it, and one thing to check first:

- **`calibrated_probability` and `score` travel together and are never merged** (ADR-0034 decision 7,
  §11.1). The raw fused score is not a probability anywhere, including in the deck.
- **The raw observation table is append-only, enforced by database triggers** created in the
  migration, not by the ORM — a rule that lives only in the ORM is one any `psql` session walks past.
  A correction is a new row pointing at the untouched original.
- **Check what a `Detection`/`InferenceVerdict` actually needs to round-trip before designing the
  tables.** The verdict carries fields no P0 table anticipated: the four guard terms, the opposing
  channels, `detection_confidence`, and a per-variable health series. Some of those belong in the
  alert payload rather than in a column.

**Both of the questions that stood here are answered (2026-09-21).**

1. **How to tag P7** — tag on the first half, transfer the Playwright smoke to P8's ledger. Written
   into the phase header above. Not a drop: the obligation moves to the phase that can discharge it.
2. **What `degradation_risk` is** — the level, not a float. **ADR-0057**, applied. The contract's
   `VariableHealth.degradation_risk` is now `DegradationRisk` (`LOW | MEDIUM | HIGH`), the enum
   lives in `schemas/common.py` and `engine/health.py` imports it, and the field is `$ref`-typed in
   `contracts/openapi.json`. **This is the first type change to the frozen contract and it is
   breaking** — anyone generating a client must regenerate.

**A defect in the suite, found while doing the above and deliberately not fixed inside that task.**
`backend/tests/unit/test_main.py::test_liveness_and_readiness_answer_differently` **fails when run
on its own** (`AttributeError: 'State' object has no attribute 'runtime'`) and passes only in a
full-suite run, because `tests/integration/api/conftest.py`'s autouse fixture has by then set
`app.state.runtime` on the module-level app. Verified pre-existing: it fails identically at
`84f5da4` with later work stashed. It is the failure that conftest's own docstring warns about — a
suite whose answers depend on how it is invoked. **Fix: give `test_main.py` its own runtime
fixture.** Left as its own task under §21's no-unprompted-refactor rule rather than folded into
P7.4c.

---

**The previous phase's closing entry, kept as the record.**

**P6 is complete and tagged `phase-6-green`. P7 is next.**

0. ~~§12.4's trust score~~: **done** (ADR-0047, `engine/trust.py`).
1. ~~Reproduce §12.1's run~~ — **done** at `516da8a`, byte-identical `results` (gate-evidence block).
2. ~~§22's phase-end code review~~: **done** (ADR-0048). Three findings, each reproduced before it
   was fixed:
   - the degradation outlook ignored the drift's direction;
   - the tree called every spike's recovery hour a calibration offset;
   - the corrector's multivariate estimator was sign-blind, and is now a fitted regression
     (`engine/multivariate.py`).
   Both benchmarks were re-run on the fixed tree; each owes a reproduction at the fix commit.
3. ~~Run §17.2's P6 gate and tag~~: **done** at `301e912`, evidence in the gate-evidence block. The gate's second half,
   "correction benchmark beats ≥3 named baselines", is read off the **re-derived** §13.4 run in
   ADR-0048 under both readings computed (five of five on mean MAE, four of five head-to-head).
   The rule was settled after the numbers were seen, and ADR-0048 says so.

Then P7: the API and database half, where §13.3's audit trail, the gated attachment of root cause
to flagged rows (ADR-0046 §4) and the narrative's root-cause wiring all land.

Everything below this line is the history of how P6 was sequenced, kept as the record.

---

**P6 is under way — all of §12 except stage 2 ships, and §13's engine half is built. §13.4's
correction benchmark is next, and it carries a debt the engine deliberately left it.**

**Why §13.4 next, and what it must settle.** It is the item that decides whether the corrector is
worth shipping at all: §13.4 requires MAE and RMSE **per fault type per severity band** against
last-value-carried-forward, linear interpolation, rolling median, KNN and MICE, and §2 already fixes
that the last two are **baselines to beat, not the method**. It also carries §13.2's unpaid debt — the
gate thresholds must be **derived from an acceptable correction error budget on `val`**, and the ones
shipped today are provisional. ADR-0042 decision 6 exists so that arrives as a defect if it is still
true when the benchmark reports.

**Two more things it owes that detection did not.** §13.4's **prediction-interval coverage** check —
does a nominal interval contain the truth as often as it claims — which §13.4 itself calls "a
calibration check most teams never think to run"; and a **generalisation answer of its own**, because
ADR-0038 §5 states plainly that §14.1's station holdout covers detection only.

**Why not stage 2.** §12.1's stage 2 is explicitly "if time", and ADR-0039 decision 5 already
fixed that the tree is the incumbent and a classifier must beat it on the sealed test set to replace
it — so it is optional work guarded by a published comparison, not a gap. §13 is neither optional nor
small: it is the *correct value* half of the problem statement, and §13.4 requires it to be
benchmarked against five named baselines, with §2 already fixing that MICE and KNN are **baselines to
beat, not the method**.

**Two things §13 will owe that detection did not.** ADR-0038 §5 states plainly that §14.1's holdout
covers detection only, so the corrector needs its own generalisation answer rather than inheriting
one. And §13.4 asks for **prediction-interval coverage** — does a nominal interval actually contain
the truth as often as it claims — which §13.4 itself calls "a calibration check most teams never
think to run". That
is the same discipline ADR-0034 applied to the fused score, and it will want a pre-registered protocol
before the first number, like everything else measured here.

**Also outstanding, and cheap: wire §12 into the narrative.** §11.3's paragraphs still end by refusing
their own assessment sentence for want of a root cause. That refusal was correct while §12 did not
exist; with §12.1 and §12.2 both green it is merely stale on any row the tree can classify. The
narrative needs no change — it already accepts both fields — so this is a caller-side wiring job at
P7, not an engine one.

**Why the rule tree and not the classifier.** §12.1 ships in two stages and is explicit about the
order: stage 1 is an **interpretable rule tree** needing no labels and fully auditable; stage 2 is a
supervised LightGBM multiclass, "if time", to be compared against stage 1 on the sealed test set —
"**if the tree wins, ship the tree — and say that you measured it.**" So the tree is not a placeholder
for the model, it is the incumbent, and the model must beat it on evidence to replace it.

**Two things already built are waiting on this.** §11.3's narrative ends every paragraph by refusing
its own assessment sentence — "no root-cause classification is available" — because §12 did not exist;
it takes `root_cause` and `faulty_variable` as optional inputs and will state them the moment they are
supplied (ADR-0036 decision 2). And §14.1's holdout covers **detection only**, so §13's corrector will
need its own generalisation answer rather than inheriting this one.

**What P6 owes, in §17.2's order:** §12.1's root-cause tree, §12.2's faulty-variable attribution, §12.3's
sensor health index, then §13's correction with §13.4's benchmark against the five named baselines —
which §2 already fixes as "MICE / KNN imputation are baselines to beat, not the core method".

**The discipline that carried P5 applies unchanged.** Every measured item was pre-registered in an ADR
before its first number, every table reproduces byte-for-byte at a later commit, and the tally in this
file is corrected rather than fudged when it drifts. Three of P5's findings came from that discipline
rather than from the code working: ADR-0034's decision 6 was wrong and its own test caught it,
ADR-0035's rung exposed a degeneracy guard this project had already been bitten by once (ADR-0017 §4),
and ADR-0038 corrected a claim this ledger had carried for two phases.

**Calibration is done, so the P8 blocker it represented is gone** — `calibrated_probability` is a
legitimate word now, and §11.1's display bands have measured occupancy behind them. **Do not let the
raw fused score be called a probability anywhere**, including in the deck; the two fields travel
together in §15's payload so they cannot be confused, and ADR-0034 decision 7 is the standing rule.

**P5 has one item left, and it is not an agent's to do: §14.4's clean-data false-alarm audit**
(follow-up 13). `make bench-isd` already writes its input — thirty disagreements per direction per
fusion variant, seeded and committed inside the results file's `audit_sample` block. What remains is
§14.4's own instruction: **hand-classify 20–30 of them** into genuine pre-existing data problems
versus false positives, and report the split. ADR-0033 decision 7 is why an agent must not: it is the
one item in §14 that deliberately requires human judgement, and an agent grading its own detector's
disagreements against its own yardstick is worth nothing.

Read **ADR-0014 §7** first (every flag in this network is `suspect`, never `erroneous`) and the
**AWS-005 finding** (that station's two records are not the same observations, so a disagreement drawn
from it may be an artefact of the join rather than a judgement about the detector).

**After that, P5 can be tagged** and P6 — §12's root-cause tree and §13's corrector — is next. Two
things already built are waiting on it: §11.3's narrative has an assessment sentence that currently
refuses itself for want of a root cause, and §14.1's holdout covers detection only, so the corrector
will need its own generalisation answer. Note what the audit found about that last one — **every channel is fitted
per station, so generalisation to an unseen station is currently not merely unmeasured but
unmeasurable**, and restating §14.1's "1–10 / 11–15" as seven-fitted / two-held-out is part of the
work, not a detail.

**Do not re-tune the fixed-weight vector, and do not reopen Channel A or B without a new ADR.** Both
temptations are live now that the numbers exist, and both would be fitting to a test set that has been
read. ADR-0030 records why each is refused.

**The single-channel table has already set P5's questions:**

1. ~~**Does `−B` cost the fusion anything?**~~ **Answered by the ablation (ADR-0030): yes, and it
   ships.** Every one of the five removals was registered before the run and every channel survived
   it, Channel B included — the single-channel table's verdict that B "leads on no fault type" did
   not translate into it being free to remove.
2. ~~**Can the guard rescue the sensitive channels on real extremes?**~~ **Answered, and the answer
   splits by variant (ADR-0032): yes on the learned fusion, no on the fixed weights.** At `λ = 0.35`
   the learned fusion buys higher extreme preservation, higher precision and a lower false-alarm rate
   for a small loss of recall, F1 essentially unchanged; on the blueprint's fixed weights every
   candidate `λ` breaks the recall floor and the guard is refused outright — which agrees with
   ADR-0030's independent finding that that vector is mispriced. The original framing follows.
   A, B and C preserve almost none
   of the holdout's real extreme events; D preserves most. **E is no longer clearly a preserver**:
   ADR-0029's whitened CUSUM traded extreme preservation for step-onset detection. That trade is
   exactly §10.5's persistence ambiguity, and §11.2's guard is where it is resolved — the `−E` row
   prices it.
3. ~~**Three follow-ups are due at P5**~~ — **12 is done** (ADR-0033, `make bench-isd`). Still open:
   the station-holdout split (11), the clean-data false-alarm audit (13, which now has its input and
   needs a human), and the ladder's "Temporal residual alone" rung (14).

Channel C's forecaster question (follow-up 15) is independent of the fusion and can run on `dev`/`val`
at any point.

**`sigma_r` is frozen and `--reseal` must not be passed again.** `test/` was re-sealed once
(ADR-0017), before any benchmark existed, and that was the only safe moment. A benchmark has now
been measured against that seal — repeatedly, identically. **Channel C's LightGBM did suggest a
different `sigma_r`** — looser at every station and variable — and it was reported (ADR-0028), not
acted on. The seal stands. The results JSON records the digest it was measured against, so a
re-seal would be detectable, but the old numbers would already be loose in the deck.

**Two defects the re-derivation surfaced, both in tests, both recorded in ADR-0017 §4.** The shared
scenario fixture built pressure and humidity from exactly-24-periodic sinusoids, which the new
estimator annihilates, so their `sigma_r` came out at about `1e-13`: every pressure and humidity
fault changed the data by nothing while still being labelled faulted, and nothing failed because
those tests assert labels and base rates rather than magnitudes. The fixture now carries seeded
aperiodic noise, and a new test asserts that a built suite's injections actually move the data.
**Channel work must not regress that** — a channel scored against a fixture whose faults move
nothing will look perfect for the wrong reason.

**The ISD validation set is ready and its limits are known** (ADR-0014 §7). Seven of nine stations
usable, and every NOAA flag in this network is "suspect" rather than "erroneous" — §14.4 measures
agreement against a conservative operational judgement, not confirmed-bad ground truth. Read
ADR-0014 §7 before writing any evaluation against it.

**Unblock the container gate, then tag P0.** Unchanged, still needs a human, still the only thing
between here and a P0 tag: `wsl --install` elevated, a restart, then `make ci` must exit 0. Per the
standing note this is a deliberate deferral to the P9 boundary and should not be re-raised as
urgent before then.

**GateGuard is on**, and both fact-forcing gates fire — `pre:bash:gateguard-fact-force` on a
session's first Bash command, `pre:edit-write:gateguard-fact-force` on new files and first edits.
This is the right side of the boundary for it: P4's channels are exactly the core it was meant to
guard. Budget a short facts preamble per new file.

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

**Deadline status, 2026-09-12 — four of these came due and none was met.** Follow-ups **11** (the
station-holdout split) and **14** (the ladder's "Temporal residual alone" rung) were due *with* the
P5 ablation table; **12** (the ISD real-label evaluation) and **13** (the clean-data false-alarm
audit) were due *at* P5. The ablation table has now shipped without any of them. They are not
quietly re-carried: all four are **open checkboxes in the P5 task list above**, which is where a
phase gate will see them, and P5 cannot be tagged while they are unticked. Recording the slip is the
point — item 11 exists precisely because it had been carried as prose rather than tracked, and
repeating that with its own deadline would be the same failure twice.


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
8. **Nothing detects a stale data profile.** `contract-verify` byte-compares `openapi.json` against
   the live app and fails on drift; the two data profiles have no equivalent, so
   `docs/DATA_PROFILE.md` or `docs/ISD_PROFILE.md` could silently fall out of step with the data
   they describe. Verified by hand this session — regenerating both produced a diff of exactly the
   `Generated:` timestamp line and nothing else, so they are currently accurate, and the *content*
   is deterministic. The timestamp is the only thing standing between here and a byte-comparison
   gate: moving it out of the document (or into a `<!-- threshold: -->`-style ignored line) would
   let `make data-profile` be checked the way `make contract-verify` is. Small, and worth doing
   before P5 starts putting measured numbers in front of judges.

9. ~~**`backend/app/eval/` is not type-checked by `make ci`** (ADR-0016).~~ **DONE** (ADR-0017).
   `[tool.mypy] files` now names `backend/app/engine` and `backend/app/eval`; mypy covers 15 source
   files and the gate is green. The baseline ladder is therefore type-checked from its first commit
   rather than retrofitted.

7. **The five-station floor in the network-consistency panel is a judgement, not a measurement**
   (ADR-0010). It is exposed as the `minimum_stations` query parameter rather than buried, so P8 can
   revise it against the vendored network (§6.2) — with an ADR, since it is part of the frozen
   surface.

10. ~~**The ladder and the channel runner disagree by a few dozen rows on one station.**~~ **DONE**
   (P9 Task 1): `bench_baselines._score_suite` now reads each suite through `on_regular_hourly_grid`,
   pinned by `backend/tests/unit/test_bench_baselines.py`. `BENCHMARKS.md` still owes the sentence
   saying so (P9 Task 2). The original entry, as written: The channel
   runner regularises the hourly grid (ADR-0022); the ladder does not, because aligning it would
   change numbers already committed. The added rows are unobserved, so precision, recall, F1 and
   average precision are untouched and only clean-row counts shift very slightly — but the two
   tables are not scored over literally identical row sets, and §14.3 compares them. **Align both at
   the single P9 benchmark run**, when everything is re-measured once anyway, and say so in
   `docs/BENCHMARKS.md`.

11. ~~**§14.1's station-holdout split does not exist anywhere.**~~ **DONE** (ADR-0038), and the
   entry below is **wrong where it calls generalisation unmeasurable** — it conflated the unsupervised
   per-station channel fits (no labels, no cross-station flow) with the supervised layer fitted on
   pooled `val` labels. Only the second can leak, and it measured cleanly: leave-one-station-out shows
   the learned fusion loses almost nothing on a station whose labels it never saw. The original text
   is kept below as written, because it drove a follow-up for two phases.

   **§14.1's station-holdout split does not exist anywhere.** §14.1 requires a second split beside
   the chronological one — hold out whole stations, train on the rest — to answer "does it work on a
   station you didn't train on?" There is no code, no test, no checkbox and no matrix row for it,
   and until this audit there was no mention of it in this ledger either. **Every channel is fitted
   per station, so generalisation to an unseen station is currently not just unmeasured but
   unmeasurable**, and that is the exact question a judge asks about a per-station model. §14.1's
   literal "stations 1–10 / 11–15" assumes 15 stations; the vendored network has nine (§6.2 permits
   8–15), so the split needs restating in proportion — seven fitted, two held out — before it is
   built. **Owner: ML Core. Due: with the P5 ablation table**, which is the first place a
   generalisation row would be reported.

12. ~~**§14.4's real-label ISD validation is acquired but never evaluated.**~~ **DONE** (ADR-0033).
   `make bench-isd` exits 0 and the differentiating move is measured: SkyGuard's flags concentrate
   significantly on the rows NOAA independently called suspect, on both fusion variants. The protocol
   — the join, the row rule, the held operating point, enrichment rather than precision, and which
   outcomes counted as acceptable — was pre-registered before the first number.
   **Two things it produced that were not asked for.** The per-variable split shows the learned fusion
   detecting **none** of the dew-point flags that dominate this network, which is a real finding about
   a *derived* variable rather than a bug. And measuring the join rather than assuming it exposed that
   **AWS-005's two records are not the same observations**, a second defect in that station beyond the
   missing pressure ADR-0014 §7 recorded. The protocol was not changed in response; disclosure was
   added. **Reproduced byte-for-byte at `76ab45a`**, seeded audit sample included.

13. ~~**§14.4's clean-data false-alarm audit has not been done.**~~ **DONE by the human**, 2026-09-14.
   Carried out against the seeded `audit_sample` in `benchmarks/results/20260912T205641Z-isd.json`, by
   point-in-time thermodynamic evaluation of the sampled rows rather than by plotting, to work around
   local plotting-environment friction. **Reported outcome, in the auditor's own terms:** SkyGuard
   correctly flags severe physical anomalies that ISD did not — a pressure excursion to 979.8 hPa
   among them — and correctly stays silent on rows ISD flagged whose thermodynamic profile is normal,
   which §14.4 anticipated as "cases where SkyGuard is right and ISD's flag is conservative".

   **What the repo does not yet hold, stated so it is not mistaken for held.** §14.4 also asks for the
   **split** to be reported — how many of the classified rows fell into "genuine pre-existing data
   problem" versus "false positive". The qualitative verdict above is recorded; the per-row table and
   its counts are not in the repo. If the auditor has them, they belong in a file under
   `benchmarks/` beside the sample they judge, and this entry should then cite it. The phase is not
   blocked on it — the judgement was made and recorded — but a deck sentence quoting a split would
   have no generated source until it lands (§14.6).

   **Original entry follows.**

   **§14.4's clean-data false-alarm audit has not been done.** Run the detector on unmodified real
   data with no injection, then **hand-classify 20–30 flags** into genuine pre-existing data
   problems versus false positives, and report the split. It is now possible — three channels and
   the FAR metric exist — and it is the only item in §14 that deliberately requires human judgement
   rather than a gate. **Owner: ML Core + QA. Due: P5.**

14. ~~**The §14.3 ladder is missing its "Temporal residual alone" rung.**~~ **DONE** (ADR-0035). All
   six pure-baseline rows are measured and the five prior rungs reproduced identically under the new
   `config_hash`. The rung is a self-contained seasonal-persistence baseline, not Channel C — rung 5
   set that precedent by being a plain `IsolationForest` rather than Channel B. It also surfaced a
   defect the project had hit once before: a `<= 0.0` degeneracy guard let an exactly-periodic series
   divide floating-point dust by dust (ADR-0017 §4's trap), now floored relative to the variable's own
   magnitude. **Reproduced byte-for-byte at `01997da`.**

15. **Channel C's forecaster is looser than seasonal persistence, and that comparison is not yet in a
   generated file** (ADR-0028). Measured ad hoc this session: Channel C's out-of-fold `σ_r` exceeds
   FaultLab's frozen `σ_r` on every station and variable. Two untested hypotheses — a tree ensemble
   predicting a level rather than a change, and no `lag_25` to form yesterday's hour-on-hour change.
   **Two parts, in order:** (a) write the comparison into `benchmarks/results/` through a runner so
   the direction stated in ADR-0028 has a generated source; (b) evaluate a change-target and
   `lag_25` **on `dev` and `val` only** — never against `test`, whose numbers have been read — and
   adopt either only on that evidence, with an ADR. It also bears on §13.4: a corrector weaker than
   persistence would lose to the named baselines. **Owner: ML Core. Due: before P6's corrector.**

17. **The model bundle is large, and P9's gate is a clean clone with no network** (ADR-0050). The
   LightGBM boosters dominate it. `docker compose up --build` must work offline on a fresh clone, so
   either the image ships a bundle or it builds one at image-build time — the first bloats the image
   and pins it to the library versions that wrote it (ADR-0049's staleness guard would then fire
   inside the container), the second puts a multi-minute fit into every build. Neither is obviously
   right and neither is decided. **Owner: ML Core + whoever owns the container. Due: before P9's
   packaging run**, and it should be settled with an ADR rather than by whoever hits it first.

18. ~~**`GET /api/v1/models/status` still answers from the fixture, and readiness still reports
   `model_registry` as not ready with the detail "no trained model until P3"**~~ — **DONE** at
   P7.4a (ADR-0054). Both routes now derive their answers from the engine and the bundle the
   lifespan actually loaded, and a test asserts the exact string "until P3" is gone. **The lesson
   is the one this entry was written to preserve:** nothing ever went red. The route returned a
   well-formed payload for four phases while saying something false, because a hardcoded status
   does not rot loudly — it keeps rendering, and it is believed precisely because it looks like a
   measurement. It has replaced itself with a *new* gap, recorded rather than hidden: the route
   serves an empty `metrics` list, because §14.6 will not let a number onto a surface without a
   named results file and nobody has chosen the published run. See "Next action".

16. **Commit `0ab54af` carries the wrong message.** It is the Channel B commit — `isolation.py`, its
   tests, ADR-0027 and the four-channel results file — but its message repeats `e4fdd71`'s roadmap
   audit text verbatim. History is not rewritten (no remote, but `main` is not amended after the
   fact); this line is the correction. Anyone bisecting for Channel B should look at `0ab54af`.

## Open decisions — need a human, not an agent

**None currently open.** The last one — how to resolve Channel E's seasonal CUSUM, and whether it
blocked the P4 tag — was decided by the human: fix before tagging, and, when the recommended design
(CUSUM on raw climatology z) failed its clean-data check, the AR(1)-whitened residual chart over
removing the view. Recorded in ADR-0029.

The previous entry here asked how deep to cut on §17.2's Day-12 reassessment. **It is withdrawn,
not answered** — ADR-0025 suspends the date-based trigger that raised it, and no time-based cut
decision is to be logged here again. Scope reductions, if any are ever wanted, are a deliberate
product choice made on their own merits and would arrive as a directive, not as a consequence of
elapsed days.

## Blockers

**One open.** `make docker-build` cannot run — WSL is not installed, so Docker Desktop's engine
never starts. Needs an elevated `wsl --install` and a restart. Blocks the P0 phase tag and nothing
else. Full entry in `docs/BLOCKERS.md`.
