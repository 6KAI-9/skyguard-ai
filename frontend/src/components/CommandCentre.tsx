"use client";

/**
 * The Command Centre, as locked in ADR-0093 (`docs/design/command-centre-final.html`):
 * sidebar | header, the hero map beside the coherence and score cards, the
 * latest-verdict strip, the newest alerts | the selected station and its evidence.
 *
 * Every region owns its loading and failure states. A read that failed says
 * the backend is unreachable and that it is retrying; it never renders an empty
 * network or zero counts, which would state something false. The selected
 * station is the operator's choice, else the most severe station.
 */
import { motion, useReducedMotion } from "motion/react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import type { InferenceVerdict, StationSummary } from "@/lib/api/client";
import { useAlerts, useStationAlerts, useStationHistory, useStations } from "@/lib/api/queries";
import { networkSummary } from "@/lib/format/situation";
import { latestVerdict, useLiveStore } from "@/lib/live/store";
import { resolveSelection, useSelection } from "@/lib/state/selection";
import { Failure as Unreachable, Loading } from "@/components/bento/ReadState";
import { StationGrid } from "@/components/bento/StationGrid";
import { CoherenceScatter } from "@/components/command/CoherenceScatter";
import { DotMap } from "@/components/command/DotMap";
import { EvidenceCard } from "@/components/command/EvidenceCard";
import { Inspector } from "@/components/command/Inspector";
import { RecentAlerts } from "@/components/command/RecentAlerts";
import { ScoreCard } from "@/components/command/ScoreCard";
import { VerdictStrip } from "@/components/command/VerdictStrip";
import { Sidebar } from "./Sidebar";

/** The header's "updated N seconds ago" re-reads the clock this often. */
const TICK_MS = 1000;

function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), TICK_MS);
    return () => clearInterval(timer);
  }, []);
  return now;
}

export function CommandCentre({ entered = true }: { entered?: boolean }) {
  const reducedMotion = useReducedMotion();
  const stations = useStations();
  const list = stations.data?.stations;
  const chosen = useSelection((s) => s.stationId);
  const selected = resolveSelection(chosen, list ?? []);

  return (
    <div className="flex h-screen overflow-hidden bg-canvas">
      <Sidebar current="/" stations={list ?? []} selected={list ? selected : null} />
      <motion.main
        className="flex min-w-0 flex-1 flex-col overflow-hidden"
        initial={reducedMotion ? false : { opacity: 0 }}
        animate={{ opacity: entered ? 1 : 0 }}
        transition={{ duration: 0.4 }}
      >
        {list ? (
          <Console list={list} selected={selected} />
        ) : (
          <Shell list={null}>
            <div className="p-8">
              {stations.isError ? <Unreachable error={stations.error} /> : <Loading what="stations" />}
            </div>
          </Shell>
        )}
      </motion.main>
    </div>
  );
}

type View = "map" | "data";

type ShellProps = {
  list: readonly StationSummary[] | null;
  view?: View;
  onView?: (v: View) => void;
  children: ReactNode;
};

function Shell({ list, view, onView, children }: ShellProps) {
  const connected = useLiveStore((s) => s.connected);
  const lastFrameAt = useLiveStore((s) => s.lastFrameAt);
  const now = useNow();
  return (
    <>
      <header className="flex items-center justify-between border-b border-rule px-10 py-6">
        <div>
          <h1 className="text-xl font-semibold text-text">Command Centre</h1>
          <p className="mt-1 text-sm text-muted" role="status">
            {list ? networkSummary(list, connected, lastFrameAt, now) : connected ? "Live" : "Reconnecting to the stream"}
          </p>
        </div>
        {view && onView ? (
          <div role="group" aria-label="View" className="flex rounded-[var(--sg-radius-control)] bg-surface p-1">
            {(["map", "data"] as const).map((v) => (
              <button
                key={v}
                type="button"
                aria-pressed={view === v}
                onClick={() => onView(v)}
                className={`rounded-[var(--sg-radius-control)] px-7 py-2 text-[15px] ${
                  view === v ? "bg-text text-on-light" : "text-text hover:bg-control"
                }`}
              >
                {v === "map" ? "Map" : "Data"}
              </button>
            ))}
          </div>
        ) : null}
      </header>
      {children}
    </>
  );
}

function Console({ list, selected }: { list: readonly StationSummary[]; selected: string }) {
  const [view, setView] = useState<View>("map");
  const select = useSelection((s) => s.select);
  const verdicts = useLiveStore((s) => s.verdicts);
  const alerts = useAlerts();
  const history = useStationHistory(selected, 24);
  const stationAlerts = useStationAlerts(selected);

  const latest = useMemo(() => {
    const out: Record<string, InferenceVerdict | null> = {};
    for (const s of list) out[s.id] = latestVerdict(verdicts, s.id);
    return out;
  }, [list, verdicts]);
  const station = list.find((s) => s.id === selected) ?? null;
  const verdict = latest[selected] ?? null;

  return (
    <Shell list={list} view={view} onView={setView}>
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_320px] gap-6 overflow-hidden px-6 pt-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="flex min-h-0 flex-col overflow-y-auto">
          <div className="grid min-h-[22rem] flex-1 grid-cols-[minmax(0,1fr)_300px] gap-4 pb-4">
            <section aria-label="Network" className="flex min-h-0 flex-col">
              <p className="mb-3 text-sm font-medium tracking-wide text-text">INDIA · LIVE</p>
              <div className="min-h-0 flex-1 rounded-[var(--sg-radius-card)] border border-rule p-2">
                {view === "map" ? (
                  <DotMap stations={list} latest={latest} selected={selected} onSelect={select} />
                ) : (
                  <div className="h-full overflow-auto p-2">
                    <StationGrid stations={list} />
                  </div>
                )}
              </div>
            </section>
            <div className="flex min-h-0 flex-col gap-4 pt-8">
              <CoherenceScatter verdicts={verdicts} selected={selected} />
              <ScoreCard stationId={selected} verdict={verdict} />
            </div>
          </div>
          <VerdictStrip stationId={selected} verdict={verdict} />
          <section aria-label="Recent alerts" className="py-2">
            {alerts.data ? (
              <RecentAlerts alerts={alerts.data.alerts} />
            ) : (
              <div className="px-6 py-3">
                {alerts.isError ? <Unreachable error={alerts.error} /> : <Loading what="alerts" />}
              </div>
            )}
          </section>
        </div>
        <div className="flex min-h-0 flex-col gap-4 overflow-y-auto pb-6">
          {station ? (
            <>
              <Inspector station={station} verdict={verdict} history={history.data} />
              <EvidenceCard
                stationId={station.id}
                verdict={verdict}
                alerts={stationAlerts.data}
                until={station.last_reported_at ?? null}
              />
            </>
          ) : (
            <p className="text-sm text-muted">No stations registered</p>
          )}
        </div>
      </div>
    </Shell>
  );
}
