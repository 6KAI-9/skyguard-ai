# P8.2 · Command Centre — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (the human chose
> native execution with full autonomy, 2026-09-24). Steps use checkbox (`- [ ]`) syntax.

**Goal:** Build §15.2's Command Centre — network map, live counts, alert stream, station grid, in
bento layout C, entered through the cold open — on P8.1's foundation, and discharge P7's
transferred Playwright smoke against a live backend.

**Architecture:** One client page under `app/page.tsx`. Every figure goes through `<Figure>`;
every station state through one severity mapping; reads come from `useStations`/`useAlerts`, which
the socket keeps current (alerts patched, stations refetched on a throttle — Task 3). The map is
an SVG on a locally-computed projection with no tiles and no network.

**Tech Stack:** Next.js 16 App Router, TanStack Query, Zustand, `motion` (Framer Motion's current
package), `d3-delaunay` (Voronoi), Vitest + Testing Library, Playwright.

**Spec:** `docs/P8_FRONTEND_SPEC.md` (§3 map, §4 motion, §5 layout C, §6 data, §7 cold open,
§10 testing). ROADMAP §15.2 row 1, §15.3, §15.4.

## Global Constraints

Everything in P8.1's plan still applies. In particular:

- **No network in the demo path.** No tiles, no CDN, no remote font. The map is computed locally.
- **Null renders as "never assessed"** via `<Figure>`/`<StateDot>` only (ADR-0060, ADR-0072).
- **Colour is state only.** `--sg-state-*` for normal/watch/suspicious/critical; `--sg-accent`
  for focus, links, active; nothing else is saturated. No glow, gradient chrome, glass, or card
  shadows. Colour literals live only in `tokens.css` (enforced by `test_frontend_offline.py`).
- **Chrome animates, data snaps** (spec §4). Springs on layout and markers; values never tween.
  `prefers-reduced-motion` disables springs, reveal and the cold open without changing a value.
- **Timestamps displayed IST** (CLAUDE.md conventions); stored and transported UTC.
- **Dependencies need a one-line ADR justification.** Files under 400 lines. TDD per task.
- **The India boundary is deferred** (human, 2026-09-24): Survey of India's portal is not
  working and no other source is officially approved. The map ships **without a national
  outline** — graticule, catchment cells and stations only — and accepts the outline later as a
  single optional layer. No community outline is substituted.

## Review Focus

1. **A station nothing has assessed** must read "never assessed" in the grid, a hollow grey marker
   on the map, and count under "never assessed" rather than "healthy" — Tasks 2, 5, 6.
2. **The backend is down or restarting**: the page must still render its shell, show the socket as
   reconnecting, and not render an empty grid that reads as zero stations — Tasks 6, 7.
3. **A burst of verdict frames** must not turn into a request storm against `/stations` — Task 3.
4. **A browser on `:3000` calling `:8000`** must be allowed by CORS, or nothing loads — Task 1.
5. **Reduced motion**: the cold open is skipped and the console is usable immediately — Task 7.

---

## File Structure

| Path | Responsibility |
|---|---|
| `backend/app/core/config.py`, `backend/main.py` | `cors_origins` setting and middleware |
| `backend/tests/integration/api/test_cors.py` | A browser origin is allowed; an unknown one is not |
| `frontend/src/lib/state/severity.ts` | `Severity` → `StationState`, counts by state |
| `frontend/src/lib/format/time.ts` | ISO UTC → IST display string |
| `frontend/src/lib/live/refresh.ts` | Throttled station refetch on verdict frames |
| `frontend/src/lib/map/geometry.ts` | Projection, graticule, Voronoi catchment cells |
| `frontend/src/components/map/NetworkMap.tsx` | The map: pan/zoom, reveal, cells, markers |
| `frontend/src/components/bento/*.tsx` | Panel, CountTiles, AlertStream, StationGrid, LiveStatus |
| `frontend/src/components/ColdOpen.tsx` | Skippable entrance |
| `frontend/src/app/page.tsx` | Command Centre composition, layout C |
| `frontend/e2e/`, `frontend/playwright.config.ts`, `scripts/smoke_stack.py` | Smoke against a live, seeded, streaming backend |

---

### Task 1: The backend admits the console's origin (CORS)

**Files:** Modify `backend/app/core/config.py`, `backend/main.py`, `docs/DECISIONS.md`.
Create `backend/tests/integration/api/test_cors.py`.

**Produces:** `settings.cors_origins: list[str]`, default `["http://localhost:3000",
"http://127.0.0.1:3000"]`, env `SKYGUARD_CORS_ORIGINS` (JSON list).

- [ ] **Step 1: Failing test** — a GET to `/health` with `Origin: http://localhost:3000` carries
  `access-control-allow-origin: http://localhost:3000`; with `Origin: http://evil.example` it
  carries no such header.
- [ ] **Step 2:** watch it fail.
- [ ] **Step 3:** `application.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
  allow_methods=["GET", "POST"], allow_headers=["Content-Type"])`. No credentials, no wildcard.
- [ ] **Step 4:** pass; `make contract-verify` still exits 0 (middleware is not contract).
- [ ] **Step 5:** ADR; commit `fix: the console's origin is admitted, and nothing else is`.

### Task 2: Severity, counts and IST — the pure helpers

**Files:** Create `lib/state/severity.ts`, `lib/format/time.ts`, and their tests.

**Produces:**
- `toStationState(s: Severity | null | undefined): StationState | null`
- `countByState(stations): { normal; watch; suspicious; critical; unassessed: number }`
- `formatIst(iso: string | null | undefined): string | null` — `"08 Jan, 14:05 IST"`.

- [ ] **Step 1: Failing tests** — each severity maps to its lowercase state; `null`/`undefined`
  stay `null`, never `normal`; `countByState([NORMAL, null, CRITICAL])` is
  `{normal:1, watch:0, suspicious:0, critical:1, unassessed:1}`; `formatIst("2024-01-08T08:35:00Z")`
  is `"08 Jan, 14:05 IST"`; `"2024-01-08T20:00:00Z"` crosses midnight to `"09 Jan, 01:30 IST"`;
  `formatIst(null)` is `null`.
- [ ] **Steps 2–4:** fail; implement with `Intl.DateTimeFormat("en-GB", { timeZone:
  "Asia/Kolkata", … hourCycle: "h23" })` assembled from `formatToParts`; pass.
- [ ] **Step 5:** commit `feat: one severity mapping, and times read in IST`.

### Task 3: Station rows follow the stream without re-deriving the backend

**Files:** Create `lib/live/refresh.ts` (+ test). Modify `app/providers.tsx`, `docs/DECISIONS.md`.

ADR-0074 left open how the grid refreshes. **Decision:** a verdict frame schedules a refetch of
`stationsQueryKey`, throttled to at most one per `STATION_REFRESH_MS` (1000 ms, a chosen value),
leading and trailing edge so a burst's last frame is always reflected. No client-side derivation,
no contract move.

**Produces:** `createStationRefresher(client, intervalMs?) → { onFrame(frame): void; dispose(): void }`

- [ ] **Step 1: Failing tests** (fake timers, `invalidateQueries` spied): 50 verdicts in one
  instant → exactly one call now and one after the interval, the last with
  `{ queryKey: stationsQueryKey }`; heartbeats and alerts never trigger; `dispose()` cancels the
  pending trailing call.
- [ ] **Steps 2–4:** fail, implement, pass; wire into `providers.tsx`, disposed in teardown.
- [ ] **Step 5:** ADR; commit `feat: station rows follow the stream by refetch, never by guesswork`.

### Task 4: Map geometry — projection, graticule, catchment cells

**Files:** Create `lib/map/geometry.ts` (+ test). `npm install d3-delaunay` and
`@types/d3-delaunay` (dev). ADR line.

**Produces:**
- `INDIA_EXTENT = { west: 67, east: 98.5, south: 6, north: 38 }` (P8.1's manifest envelope)
- `createProjection(width, height) → { project(lon, lat): [x, y] }` — equirectangular with
  `cos(22°)` longitude compression, fitted and centred, y downwards.
- `graticule(step) → { lon, lat }[]` — dots inside the extent.
- `catchmentCells(points, width, height) → string[]` — Voronoi, clipped, one path per point.

- [ ] **Step 1: Failing tests** — Delhi projects above and west of Chennai; all four extent
  corners land inside the viewport; every graticule dot lies within the extent and there are
  more than a hundred at step 2; three points give three closed paths (`/^M.*Z$/`); no points
  give `[]` without throwing.
- [ ] **Steps 2–5:** fail, implement via `Delaunay.from(points).voronoi([0,0,w,h]).renderCell(i)`,
  pass, commit `feat: the map's geometry is computed here, from our own registry`.

### Task 5: `NetworkMap` — pan, zoom, reveal, cells, markers

Load `frontend-design:frontend-design` before this task (§15.4 names it for the shell).

**Files:** Create `components/map/NetworkMap.tsx`, `components/map/NetworkMap.test.tsx`.
`npm install motion`. ADR line.

Behaviour (spec §3, §4):
- SVG in a fixed viewBox; pan by pointer drag, zoom by wheel (clamped 1–6×), both on springs;
  under reduced motion the transform is set directly.
- Two dot layers: a dim base graticule and a bright copy masked by one circle following the
  cursor. Brightness changes, hue does not. Only the mask circle moves per frame.
- Catchment cells filled with the station's state token at low opacity; unassessed cells unfilled;
  hairline seams.
- Marker: dot in the state token; unassessed is hollow grey; non-normal stations get a ring.
  Each marker is a link to `/stations/{id}` whose accessible name is the station and its state.
- A caption says the national outline is pending an officially approved source.

- [ ] **Step 1: Failing tests** — one link per station named e.g. `AWS-001 … critical`; a
  null-status station is named `… never assessed`; three stations give three `[data-cell]`
  elements; the "boundary pending" caption is present.
- [ ] **Steps 2–5:** fail, implement, pass, commit
  `feat: the network map, offline, with no border it cannot vouch for`.

### Task 6: The bento tiles — counts, alert stream, station grid, live status

**Files:** Create `components/bento/{Panel,CountTiles,AlertStream,StationGrid,LiveStatus}.tsx`
and tests.

- `<Panel title>` — hairline border, card radius, no shadow.
- `<CountTiles stations>` — four state tiles plus "never assessed", each a labelled group.
- `<AlertStream alerts>` — newest first; severity, station, root cause, faulty variable, raised
  time in IST; closed alerts muted; empty state "No active alerts." Rows link to `/alerts/{id}`.
- `<StationGrid stations>` — a table: id, name, state, health, trust, last report (IST);
  `null` last report → "never reported".
- `<LiveStatus>` — "Live" / "Reconnecting…"; when `gaps > 0`, "Stream gap ×N".

- [ ] **Step 1: Failing tests** — an unassessed station's row shows "never assessed" at least
  three times, "never reported", and no `0`; counts put a null status under "never assessed";
  the empty alert stream says so; an alert's raised time reads `14:05 IST` and names its faulty
  variable; a sequence jump in the store makes "Stream gap" visible.
- [ ] **Steps 2–5:** fail, implement, pass, commit
  `feat: the Command Centre's tiles, every figure through the null rule`.

### Task 7: The page — layout C and the cold open

**Files:** Replace `app/page.tsx`; create `components/ColdOpen.tsx`,
`components/CommandCentre.tsx`, and tests.

- Layout C (spec §5): at ≥ 1280 px a 12-column grid — map rows 1–2 cols 1–5; counts row 1
  cols 6–12; alert stream row 2 cols 6–12; station grid row 3 full width. One column below.
- Panels enter with staggered springs; the data inside them does not animate.
- `ColdOpen`: black stage, display-size wordmark; dismisses after its sequence or on click/key;
  not shown at all under reduced motion.
- Loading renders chrome with "Loading…"; a failed read says "Backend unreachable — retrying",
  never an empty grid that reads as zero stations.

- [ ] **Step 1: Failing tests** — ColdOpen's skip button calls `onDone`; under reduced motion
  `onDone` fires immediately; with a rejecting fetch, the Command Centre shows
  "Backend unreachable".
- [ ] **Steps 2–5:** fail, implement, pass; `make frontend-lint && make frontend-build`; commit
  `feat: the Command Centre, in layout C, entered through the cold open`.

### Task 8: The Playwright smoke — P7's transferred gate

**Files:** Create `frontend/playwright.config.ts`, `frontend/e2e/command-centre.spec.ts`,
`scripts/smoke_stack.py`. Modify `Makefile` (`frontend-smoke`), `frontend/package.json`,
`frontend/vitest.config.ts` (exclude `e2e/`), `docs/STATE.md`, `docs/DECISIONS.md`.
`npm install -D @playwright/test`; `npx playwright install chromium` (a dev-time download, not
the demo path).

`scripts/smoke_stack.py` starts a throwaway backend: a temp SQLite file, `alembic upgrade head`,
the seed, and uvicorn on `:8000` with the simulator enabled at a fast interval. Playwright's
`webServer` starts it and `next start` on `:3000`.

- [ ] **Step 1: The spec** — open `/`, skip the cold open, expect nine station rows, the live
  indicator reading "Live", a map link for `AWS-001`, and at least one "never assessed" (eight
  stations are seeded but never streamed).
- [ ] **Step 2:** `make frontend-smoke` exits 0. Prove it can fail by pointing the page at a dead
  backend port and watching the row assertion fail.
- [ ] **Step 3:** tick P8's Playwright checkbox in STATE with the exit code; commit
  `test: the Playwright smoke P7 could not run, run against a live backend`.

---

## Self-Review

- **Spec coverage.** §3 map: Tasks 4–5 (boundary deferred, recorded). §4 motion: Tasks 5, 7.
  §5 layout C: Task 7. §6 data: P8.1 plus Task 3. §7 cold open: Task 7. §10 testing: null rule
  (Tasks 2, 5, 6), sequence-gap marker (Task 6), reduced motion (Task 7), Playwright (Task 8).
  Contract conformance is already gated (ADR-0070). The accessibility review and the other four
  pages are P8's, not P8.2's, and remain in STATE.
- **Out of scope, written down.** CardStack (Station Detail's), INJECT (FaultLab's), the results
  slide (blocked on the published-run question, spec §11).
- **Types.** `StationState`, `Severity`, `StationSummary`, `AlertSummary`, `LiveFrame`,
  `stationsQueryKey` are used with the names P8.1 defined.
- **Deliberate compression.** Test assertions are stated precisely rather than reproduced as code:
  the plan is executed in the same session that wrote it, and the tests land in the commits.
