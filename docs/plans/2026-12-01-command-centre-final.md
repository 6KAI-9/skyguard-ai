# Command Centre — final design (ADR-0093) Implementation Plan

> **For agentic workers:** execute task by task (superpowers:executing-plans). TDD per task: failing
> test first, then the code, then `npx vitest run` (and the named pytest) green, then commit.

**Goal:** Build `docs/design/command-centre-final.html` as the live Command Centre. The design is
locked (ADR-0093); this plan supersedes the pilot plan's (`2026-09-28-console-redesign-pilot.md`)
palette and layout. Its guarantees (null is never healthy, state named in words, figures only at a
measured value, channel F hidden at 0.0, no runtime fetches) carry over unchanged.

**Layout (1440×900, from the mock):** sidebar | main = [header: title + network summary + Map/Data
toggle] / [stage: hero map · stack (coherence scatter, anomaly score)] / [latest-verdict strip] /
[recent alerts] | right column = [selected-station inspector] / [evidence card].

**No backend or contract change.** Sources: `StationSummary` (list), the socket's `InferenceVerdict`
buffer (latest verdict per station, the coherence scatter), `StationHistory` (24 h ranges),
`AlertList` (recent alerts, 30-day flagged hours).

## Decisions taken while implementing (recorded in ADR-0094)

- Watch and suspicious hues are not in the mock; they extend its ramp towards crimson
  (amber, orange) and stay distinct from the violet selection and the ice accent.
- The mock's Alerts and Evidence nav items, the round header buttons (search, presenter, export,
  more) and "Compare" have no page or feature yet. ADR-0092 rule 8 (a destination appears only
  once it exists) stands, so they are left out rather than drawn as dead controls.
- Default selection: the most severe station, ties to the lowest id; `NARRATIVE_STATION` when all
  are normal or unassessed.
- "Last 30 days" is relative to the station's last report, not the wall clock (the demo replays a
  recorded year).
- India stays credited (ADR-0087): a faint outline path and the Natural Earth line remain under the
  dot field.

## Tasks

1. **Tokens** — final palette in `tokens.css` under the existing names, plus `--sg-soft`,
   `--sg-selection`, `--sg-map-dot`. Test: `backend/tests/unit/test_frontend_palette.py`.
2. **Selection store + latest verdict** — `lib/state/selection.ts` (`useSelection`,
   `defaultStation`), `latestVerdict`/`useLatestVerdict` and `lastFrameAt` in the live store.
3. **Network summary** — `lib/format/situation.ts`: "9 stations · 8 normal, 1 critical · Live,
   updated 12 seconds ago"; "Reconnecting to the stream" when the socket is down; unassessed
   stations counted as "not yet assessed", never as normal.
4. **Verdict stages** — `lib/format/pipeline.ts`: QC, Channels, Fusion, Guard, Cause, Fix, each
   pass/flag/skip with a short result.
5. **Dot map** — `lib/map/dots.ts` (point-in-polygon, deterministic land dots, orb dots) and
   `components/command/DotMap.tsx`: station orbs as buttons, selection frame, hover card, critical
   pulse, outline + credit.
6. **Stack cards** — `CoherenceScatter.tsx` (T vs Td over the verdict buffer, selected station
   boxed) and `ScoreCard.tsx`.
7. **Verdict strip + recent alerts** — `VerdictStrip.tsx`, `RecentAlerts.tsx`.
8. **Inspector** — `ui/RangeMeter.tsx`, `ui/RingGauge.tsx`, `command/Inspector.tsx`.
9. **Evidence card** — `command/EvidenceRadar.tsx`, `command/FlaggedHours.tsx`,
   `command/EvidenceCard.tsx`.
10. **Shell + composition** — `components/Sidebar.tsx`; `CommandCentre.tsx` rewritten; Map/Data
    toggle (Data = the existing station table); `CountTiles` retired.
11. **Gate** — e2e smoke updated; `make ci`; screenshots at 1440×900 and 1920×1080; ADR-0094;
    `docs/STATE.md`.
