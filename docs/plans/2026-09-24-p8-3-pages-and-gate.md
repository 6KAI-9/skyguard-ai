# P8.3 · The four remaining pages, and P8's gate — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Native execution with
> full autonomy (human, 2026-09-24). Steps use checkbox (`- [ ]`) syntax.

**Goal:** Build §15.2's Station Detail, Alert Investigation, Sensor Health and FaultLab pages on
P8.1/P8.2's foundation, and meet §17.2's P8 gate: `npm run build` and **Playwright: inject fault →
alert appears with XAI**.

**Architecture:** Same as P8.2 — client-owned reads through generated types, every figure through
`<Figure>`, every state through `toStationState`, labels through `lib/format/labels.ts`. Charts are
a small hand-written SVG primitive, not a chart library: §15.3 names Recharts' whole-SVG re-render
as the live-chart risk, the spec forbids tweening values, and nine stations × three variables of
history is well within what an SVG path draws directly.

**Spec:** `docs/P8_FRONTEND_SPEC.md`; ROADMAP §15.2 rows 2–5, §15.3, §17.2 P8 row, §19.

## Global Constraints

All of P8.2's, plus:

- **Null never becomes zero in a chart.** A null observed value breaks the line; it is never drawn
  at 0 or interpolated across (ADR-0060; spec §4 "the telemetry line never interpolates").
- **No predicted failure date** (§20.1): drift shows "time to threshold under linear continuation"
  with its interval, never a date.
- **The narrative station is `AWS-001`**, bound in one constant (`lib/demo.ts`, spec §8).
- **FaultLab never reaches sealed scenarios** — the backend refuses them; the UI lists them marked
  sealed and disabled, and surfaces any refusal body verbatim.
- **Feedback is a human decision**: the three buttons post `confirmed | genuine | false_alarm` and
  show the recorded decision; nothing is pre-selected.

## Review Focus

1. **A station with no history** (eight of nine in the demo) — Station Detail must say "no readings
   yet", not draw an empty axis that looks like a flat line. Task 3.
2. **A 409 from inject** (no stream for that station) — FaultLab must show the backend's reason.
   Task 6.
3. **Feedback posted twice / network failure** — the buttons disable while posting and show the
   error; a recorded decision is shown as recorded. Task 4.
4. **Drift with no estimate** (`drift: null`) — Sensor Health says "not enough history", never a
   slope of 0. Task 5.
5. **Network consistency below `minimum_stations`** — "insufficient network coverage", who
   reported, no z-scores (STATE's ADR-0008 checkbox). Task 3.

---

### Task 1: Read hooks, mutations, shared chrome

**Files:** Modify `lib/api/queries.ts`, `lib/api/client.ts`; create `lib/api/mutations.ts`,
`lib/demo.ts`, `components/AppHeader.tsx` (+ tests). Modify `components/Console.tsx`.

**Produces:** `useStation(id)`, `useStationHistory(id, hours)`, `useStationHealth(id)`,
`useAlert(id)`, `useScenarios()`, `useNetworkConsistency(variable)`; `postJson<T>(path, body)`;
`useFeedback(alertId)`, `useInject()`; `NARRATIVE_STATION = "AWS-001"`; `<AppHeader current />`
with links to Command Centre, Sensor Health, FaultLab, and `LiveStatus`.

Tests: `postJson` sends JSON and surfaces a refusal body as `ApiError`; `AppHeader` marks the
current page with `aria-current="page"`.

### Task 2: The chart primitive

**Files:** Create `components/charts/TimeSeries.tsx`, `lib/charts/path.ts` (+ tests).

**Produces:** `linePath(points, x, y): string` — `M…L…` with a new `M` after every null (a gap,
never a zero); `<TimeSeries series height />` — SVG, axis ticks in IST, no animation on values;
`<Sparkline points />`.

Tests: nulls split the path into separate subpaths; an all-null series draws nothing; a single
point draws a dot-length segment rather than throwing.

### Task 3: Station Detail — `/stations/[id]`

**Files:** Create `app/stations/[id]/page.tsx`, `components/station/*` (+ tests).

Content (§15.2 row 2): header with id, name, state, trust; **VariableStack** — the CardStack the
spec adopts for T/P/RH, one card forward at a time with springs, each card carrying its variable's
health and a sparkline (arrow keys and buttons move the stack); **observed vs expected** charts per
variable over 24 h; **anomaly score timeline**; **digital-twin profile**; **anomaly history** (this
station's alerts); **network consistency** for the selected variable (ADR-0008: presentation only,
"insufficient network coverage" below the minimum, who reported without z-scores). History
refetches every 5 s while the socket is live. Unknown station → the backend's refusal, stated.

Tests: unassessed station renders "never assessed" health per variable and "no readings yet"
instead of charts; insufficient coverage shows who reported and no z-score; the stack moves
forward on ArrowRight.

### Task 4: Alert Investigation — `/alerts/[id]`

**Files:** Create `app/alerts/[id]/page.tsx`, `components/alert/*` (+ tests).

Content (§15.2 row 3): score, calibrated probability (or "uncalibrated"), detection confidence,
severity, root cause with confidence, **faulty variable**, **XAI contribution bars** (weights,
sorted), the **narrative paragraph**, evidence per channel, the extreme-event guard's verdict and
reasons, **raw vs corrected** per variable (observed, corrected value, prediction interval,
method; "not corrected" when `applied` is false), and **accept / reject / flag-as-genuine** →
`confirmed | false_alarm | genuine`. Emphasis on the feedback controls (showpiece motion, spec §4).

Tests: contribution bars are sorted by weight with labels; `correction.applied=false` reads "not
corrected" and shows no corrected value; clicking "Flag as genuine" posts `genuine` and then shows
the recorded decision; a failed post shows the error and re-enables the buttons.

### Task 5: Sensor Health — `/health`

**Files:** Create `app/health/page.tsx`, `components/health/*` (+ tests).

Content (§15.2 row 4): per station, per variable: health, drift slope/day with CI, time to
threshold under linear continuation (labelled, never a date), degradation risk (as text and
weight), health trend sparkline; the maintenance recommendation table sorted by risk. Stations
with empty `current` → "never assessed".

Tests: `drift: null` reads "not enough history"; risk HIGH sorts first; time to threshold is
labelled "under linear continuation" and no date string appears.

### Task 6: FaultLab — `/faultlab`

**Files:** Create `app/faultlab/page.tsx`, `components/faultlab/*`, `lib/live/latency.ts`
(+ tests).

Content (§15.2 row 5): selectors for station (default `NARRATIVE_STATION`), fault type, severity
band, duration, variable; the scenario list (sealed ones shown and disabled); the **INJECT**
button — the showpiece control, accent-coloured, spring press; the acknowledgement; a **live
detection latency readout**: time from the ack to the first non-normal verdict for that station
arriving on the socket, and the alert it raised with a link to its investigation page.

Tests: latency ignores other stations and normal verdicts; a 409 shows the backend's detail;
sealed scenarios render disabled.

### Task 7: P8's gate — inject → alert → XAI, in Playwright

**Files:** Create `frontend/e2e/inject-to-xai.spec.ts`. Modify `docs/STATE.md`,
`docs/DECISIONS.md`.

The spec opens FaultLab, injects a severe spike into AWS-001's temperature, waits for the raised
alert, follows it to its investigation page, and asserts the XAI contribution bars, the narrative,
the faulty variable and the feedback controls. `npm run build` and `make frontend-smoke` exit 0 →
P8's §17.2 gate. Then the accessibility review (§22), the ledger, and the phase-end code review
before any tag.

---

## Self-Review

- **Coverage.** §15.2 rows 2–5 → Tasks 3–6; §17.2 P8 gate → Task 7; STATE's ADR-0008 checkbox →
  Task 3; the null-rendering checkbox closes when Tasks 3–5 land. `GET /alerts` bounding stays
  open (a contract move) — no page needs paging at nine stations.
- **Deliberate compression.** Tests are specified by assertion rather than as code: the plan is
  executed in the session that wrote it, and the tests land with each commit.
