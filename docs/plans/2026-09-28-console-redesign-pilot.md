# Console redesign — pilot (shell + Command Centre) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild the console's shell and the Command Centre in ADR-0092's design — palette A, glass, rail + hero + inspector + pipeline strip — and stop for the human's review before any other page changes.

**Architecture:** Tokens change in `tokens.css` only. New primitives (`GlassPanel`, `RingGauge`, `RangeMeter`) live in `src/components/ui/`. Command Centre composites (`NetworkRing`, `PipelineStrip`, `EvidenceRadar`, `StationInspector`, `Headline`) live in `src/components/command/`. A zustand selection store holds the selected station; `useLatestVerdict` reads the newest verdict per station from the live socket store. No backend or contract change: every field the pilot shows is already in `StationSummary`, `StationHistory` or the socket's `InferenceVerdict`.

**Tech Stack:** Next.js 16 (read `frontend/node_modules/next/dist/docs/` before writing Next-specific code — see `frontend/AGENTS.md`), React 19, Tailwind 4 (theme cleared to `--sg-*` tokens), motion 13, zustand, vitest + Testing Library, Playwright.

**Spec:** `docs/P8_FRONTEND_SPEC.md` (Revision 2026-09-28) and `docs/DECISIONS.md` ADR-0092.

## Global Constraints

- Colour literals only in `frontend/src/styles/tokens.css` (`backend/tests/unit/test_frontend_offline.py`); token names `--sg-state-{normal,watch,suspicious,critical,unknown}` keep existing.
- Nothing fetched at runtime: fonts bundled via `@fontsource-variable/*`; no CDN.
- Null means "never assessed" (ADR-0060): never drawn as healthy, never counted as normal, no ring or meter fill.
- A figure is shown only at a measured value: rings sweep, then the number appears; no count-up. Reduced motion: number immediately.
- State is always named in words beside its colour (colour-blind second channel).
- Glow originates in data; chrome glows only as a hover sheen answering the cursor. Gradients within one hue family.
- Files under 400 lines. TDD: failing test first, every task. `npm run lint`, `npm test`, `npm run build` green before each commit.
- New dependency (`@fontsource-variable/jetbrains-mono`) gets its one-line justification in `docs/DECISIONS.md` in the same commit.

## Review Focus

- A station with no verdict yet (fresh page, socket not delivered): inspector and pipeline strip say "waiting for the next reading", never blank or zero.
- A verdict with `correction.applied === false` or a null interval: no "corrected" band is drawn; the raw value is still shown.
- Channel F (`reanalysis`) at 0.0: absent from the radar (ADR-0089), exactly as `shownChannels` does.
- Socket disconnected: the headline says the stream is reconnecting rather than "network steady".
- Reduced motion: rings render filled and figures present on first paint (no hidden numbers).

---

### Task 1: Palette A tokens and the mono face

**Files:** Modify `frontend/src/styles/tokens.css`, `frontend/src/app/fonts.ts`, `frontend/src/app/globals.css`, `frontend/package.json`, `docs/DECISIONS.md`. Test: `backend/tests/unit/test_frontend_palette.py` (new).

**Interfaces:** Produces tokens `--sg-canvas --sg-canvas-glow --sg-surface --sg-glass --sg-glass-edge --sg-text --sg-muted --sg-accent --sg-accent-hover --sg-state-* --sg-glow-*`, Tailwind `font-mono`, and `monoStack` from `fonts.ts`.

- [ ] Step 1: failing test (values copied from ADR-0092, the decision's source):

```python
PALETTE = {
    "--sg-canvas": "#070b18",
    "--sg-surface": "#101830",
    "--sg-text": "#e8eeff",
    "--sg-accent": "#7cc4ff",
    "--sg-state-normal": "#5fd1e6",
    "--sg-state-watch": "#8c9cff",
    "--sg-state-suspicious": "#b784ff",
    "--sg-state-critical": "#ff4fa0",
}


def test_tokens_carry_palette_a() -> None:
    tokens = TOKENS.read_text(encoding="utf-8").lower()
    for name, value in PALETTE.items():
        assert f"{name}: {value}" in tokens, name
```
- [ ] Step 2: `uv run pytest backend/tests/unit/test_frontend_palette.py -q` → FAIL.
- [ ] Step 3: rewrite `tokens.css`; add glass, edge and glow tokens; install the mono font; export `monoStack`; register `--font-mono`.
- [ ] Step 4: palette and offline tests pass; `npm run build` passes.
- [ ] Step 5: commit `feat: palette A tokens and a bundled mono face (ADR-0092)`.

### Task 2: GlassPanel and the luminous canvas

**Files:** Create `frontend/src/components/ui/GlassPanel.tsx`, `ui/ui.test.tsx`; modify `globals.css` (body background: radial `--sg-canvas-glow` over `--sg-canvas`).

**Interfaces:** `GlassPanel({ title?; aside?; interactive?; tint?: StationState | null; className?; children })` renders `<section aria-label={title}>`; when `interactive`, pointer moves set `--sheen-x/--sheen-y`; `data-tint` carries the state for the edge light.

- [ ] Step 1: failing tests:

```tsx
it("is a labelled section", () => {
  render(<GlassPanel title="Network">x</GlassPanel>);
  expect(screen.getByRole("region", { name: "Network" })).toBeInTheDocument();
});
it("moves its sheen with the pointer when interactive", () => {
  render(<GlassPanel title="A" interactive>x</GlassPanel>);
  const panel = screen.getByRole("region", { name: "A" });
  fireEvent.pointerMove(panel, { clientX: 40, clientY: 10 });
  expect(panel.style.getPropertyValue("--sheen-x")).not.toBe("");
});
it("carries its station state for the edge light", () => {
  render(<GlassPanel title="B" tint="critical">x</GlassPanel>);
  expect(screen.getByRole("region", { name: "B" })).toHaveAttribute("data-tint", "critical");
});
```
- [ ] Steps 2–5: implement (backdrop blur, 1 px inset edge, hover-only radial sheen, tint edge light), run, commit.

### Task 3: StateDot becomes a state pill

**Files:** Modify `frontend/src/components/state/Figure.tsx`, `Figure.test.tsx`.

**Interfaces:** `StateDot({ state })` keeps its signature so every page picks up the new look; renders a glass pill with `data-state`, tinted fill, the state in words; unassessed is hollow, `data-state="unknown"`, "never assessed".

- [ ] Step 1: failing test for `data-state` and text; Steps 2–5.

### Task 4: RingGauge — sweep, then the number

**Files:** Create `frontend/src/components/ui/RingGauge.tsx`; tests in `ui/ui.test.tsx`.

**Interfaces:** `RingGauge({ value: number | null; label: string; size?: number })`, `SWEEP_MS = 650`. `role="meter"` with `aria-valuenow` from first paint; visible figure after `SWEEP_MS`; immediately under reduced motion; null → "never assessed", no arc, no meter.

- [ ] Step 1: failing tests (fake timers; `useReducedMotion` mocked per test):

```tsx
it("shows the figure only once the ring has swept", () => {
  vi.useFakeTimers();
  render(<RingGauge value={73} label="Health" />);
  expect(screen.queryByText("73")).not.toBeInTheDocument();
  act(() => vi.advanceTimersByTime(SWEEP_MS));
  expect(screen.getByText("73")).toBeInTheDocument();
});
it("never shows an intermediate figure", () => {
  vi.useFakeTimers();
  render(<RingGauge value={73} label="Health" />);
  act(() => vi.advanceTimersByTime(SWEEP_MS / 2));
  expect(screen.queryByText(/^\d+$/)).not.toBeInTheDocument();
});
it("draws nothing for a station never assessed", () => {
  render(<RingGauge value={null} label="Health" />);
  expect(screen.getByText(/never assessed/i)).toBeInTheDocument();
  expect(screen.queryByRole("meter")).not.toBeInTheDocument();
});
```
plus a reduced-motion test (figure present at once).
- [ ] Steps 2–5.

### Task 5: RangeMeter — value in its 24-hour range

**Files:** Create `ui/RangeMeter.tsx`; tests in `ui/ui.test.tsx`.

**Interfaces:** `RangeMeter({ value: number | null; low: number | null; high: number | null; unit: string; label: string })`; marker at `(value-low)/(high-low)`, clamped to 0–100 %; ends printed with a "24 h" caption; null value → no marker and "never assessed"; `low === high` → centred. <!-- threshold: geometry of the meter, not a measurement -->

- [ ] Step 1: failing tests: `left` is `50%` for 20 in 10–30; null → no marker; equal bounds → `50%`. Steps 2–5. <!-- threshold: expected test geometry, not a measurement -->

### Task 6: Selection store and latest verdict

**Files:** Create `frontend/src/lib/state/selection.ts`, `selection.test.ts`; add `latestVerdict`/`useLatestVerdict` to `frontend/src/lib/live/store.ts` (+ `store.test.ts`).

**Interfaces:** `useSelection(): { stationId: string; select(id: string): void }` defaulting to `NARRATIVE_STATION`; `latestVerdict(verdicts, stationId): InferenceVerdict | null` (newest by `timestamp`); `useLatestVerdict(stationId)`.

- [ ] Step 1: failing tests: default AWS-001; `select` changes it; newest of two verdicts returned; null for a station with none. Steps 2–5.

### Task 7: NetworkRing replaces the count tiles

**Files:** Create `frontend/src/components/command/NetworkRing.tsx`, `command/command.test.tsx`. Remove `bento/CountTiles.tsx` and its tests in the same commit that moves their guarantee here.

**Interfaces:** `NetworkRing({ stations: StationSummary[]; selected: string; onSelect(id: string): void })`; one `button` segment per station named `"<id> <name>, <state | never assessed>"`; centre text from `steadyCount`.

- [ ] Step 1: failing tests:

```tsx
it("never folds an unassessed station into the steady count", () => {
  render(<NetworkRing stations={[s("AWS-001", "NORMAL"), s("AWS-002", null)]} selected="AWS-001" onSelect={() => {}} />);
  expect(screen.getByText("1 of 2 steady")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /AWS-002.*never assessed/ })).toBeInTheDocument();
});
it("selects a station from its segment", () => {
  const onSelect = vi.fn();
  render(<NetworkRing stations={[s("AWS-001", "CRITICAL")]} selected="AWS-001" onSelect={onSelect} />);
  fireEvent.click(screen.getByRole("button", { name: /AWS-001.*critical/ }));
  expect(onSelect).toHaveBeenCalledWith("AWS-001");
});
```
- [ ] Steps 2–5.

### Task 8: Headline — the situation in words

**Files:** Create `frontend/src/lib/format/situation.ts` (+ test), `command/Headline.tsx`.

**Interfaces:** `situation(stations, connected: boolean): string`, most severe first: disconnected → "Reconnecting to the stream"; any critical → "<id> critical — <n> station(s) need attention"; any watch/suspicious → "<n> station(s) under watch"; all normal → "Network steady: <n> of <n> normal"; unassessed stations append "· <k> not yet assessed".

- [ ] Step 1: failing table test for every rule. Steps 2–5.

### Task 9: PipelineStrip — how the newest verdict was reached

**Files:** Create `command/PipelineStrip.tsx`, `lib/format/pipeline.ts` (+ test).

**Interfaces:** `stages(verdict): Stage[]`, `Stage = { key: "qc" | "channels" | "fusion" | "guard" | "cause" | "correction"; status: "pass" | "flag" | "skip"; result: string }`:
- qc: any `qc_flags` value in {3, 9} → flag "QC flag on <variable>"; else pass "All readings admissible".
- channels: strongest shown channel → "Strongest: <label> <score>".
- fusion: `anomaly.flagged` → flag "Score <score> over the operating point"; else pass "Score <score> under the operating point".
- guard: GENUINE_EXTREME → pass "Genuine extreme — kept"; SENSOR_FAULT → flag "Sensor fault — rejected"; INDETERMINATE → skip "Not decisive".
- cause: flagged → flag "<ROOT_CAUSE_LABEL> in <variable>"; else skip "No fault to attribute".
- correction: `applied` → flag "Corrected to <value> (<lo>–<hi>)"; else skip "No correction needed".
`PipelineStrip({ verdict: InferenceVerdict | null; stationId })`; null → "Waiting for the next reading from <id>". Stage tabs in the mono face.

- [ ] Step 1: failing tests for each mapping and the null case. Steps 2–5.

### Task 10: EvidenceRadar

**Files:** Create `command/EvidenceRadar.tsx` (+ tests in `command.test.tsx`).

**Interfaces:** `EvidenceRadar({ evidence: EvidenceScores; contributions; state })` — axes from `shownChannels(contributions)`; polygon in the verdict's state hue; every axis labelled with channel name and score.

- [ ] Step 1: failing tests: five axes without reanalysis; six when it contributed. Steps 2–5.

### Task 11: StationInspector

**Files:** Create `command/StationInspector.tsx` (+ tests).

**Interfaces:** `StationInspector({ station: StationSummary; verdict: InferenceVerdict | null; history: StationHistory | undefined })`: name + `StateDot`; T/P/RH `RangeMeter` (value from `verdict.observed`, bounds from `history` observed min/max); dew point secondary; health and trust `RingGauge`; when `correction.applied` with an interval, a "Corrected" row with raw value, corrected value and interval; `EvidenceRadar` + `explanation.narrative`; "Open station" link to `/stations/<id>`.

- [ ] Step 1: failing tests: raw value visible when a correction is applied; no "Corrected" row when not applied; no verdict → "Waiting for the next reading". Steps 2–5.

### Task 12: Map — orbs with light, no dot grid, selection

**Files:** Modify `map/NetworkMap.tsx`, `map/StationMarker.tsx`, their tests.

**Interfaces:** `NetworkMap({ stations; selected?: string; onSelect?(id: string): void })`; with `onSelect` a marker is a `button` that selects; without it, a link as today. Halo grows with severity; only critical pulses; selected marker ringed. Dot grid and reveal field removed.

- [ ] Step 1: failing tests: no `[data-grid-dot]`; clicking a marker calls `onSelect`; normal has no `.sg-pulse`, critical has one. Existing null-state and outline tests keep passing. Steps 2–5.

### Task 13: Rail and the new Command Centre

**Files:** Create `components/Rail.tsx` (+ test); rewrite `components/CommandCentre.tsx`; modify `Console.tsx`. `AppHeader` stays for the other pages until their plan.

**Interfaces:** `Rail({ current })` lists only existing destinations (`/`, `/health`, `/faultlab`) with `aria-current` on the active one. Layout: rail | [Headline + LiveStatus; map hero with NetworkRing floating; PipelineStrip; one GlassPanel with Stations | Alerts tabs] | StationInspector.

- [ ] Step 1: failing tests: rail marks the current page; headline, ring and AWS-001 inspector render by default; choosing a ring segment changes the inspector's station. Steps 2–5.

### Task 14: Smoke, screenshots, review gate

**Files:** Modify `frontend/e2e/command-centre.spec.ts`.

- [ ] Step 1: new smoke guarantees: nine ring segments, none "never assessed" once streamed; inspector shows AWS-001; selecting AWS-004 updates it; outline drawn and credited; "Open station" navigates in-app.
- [ ] Step 2: `make frontend-smoke` exit 0; `make ci` green.
- [ ] Step 3: screenshots at 1440×900 and 1920×1080 to the human; **stop for review**.
- [ ] Step 4: commit; update `docs/STATE.md`.

## Next plans (after review)

1. The shell on Sensor Health, FaultLab, Station Detail, Alert Investigation; Stations and Alerts list pages; the Evidence page.
2. Features: extreme-vs-fault split view; presenter mode; Ctrl+K palette; drift projection.
3. Optional 3D hero toggle; Figma before/after capture.
