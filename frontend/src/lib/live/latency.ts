/**
 * Detection latency for FaultLab's readout (§15.2 row 5).
 *
 * Latency is measured to the injected station's first *alert* raised at or
 * after the fault began — the system's own decision that something is wrong —
 * not to a verdict's severity label. The live stack raises alerts whose verdict
 * severity reads NORMAL (ADR-0080), so a readout keyed on severity would wait
 * for ever while the alert stream already shows the fault caught.
 *
 * The injection's `starts_at` is the stream's own timestamp, so the search runs
 * in stream time. `readingIndex` counts the station's verdicts from the fault's
 * start up to the alert, so 0 means the first faulted reading raised it.
 */
import type { AlertSummary, InferenceVerdict } from "@/lib/api/client";

export function firstAlertAfter(
  alerts: readonly AlertSummary[],
  verdicts: readonly Pick<InferenceVerdict, "station_id" | "timestamp">[],
  stationId: string,
  sinceIso: string,
): { alert: AlertSummary; readingIndex: number } | null {
  const since = Date.parse(sinceIso);
  const raised = alerts
    .filter((a) => a.station_id === stationId && Date.parse(a.raised_at) >= since)
    .sort((a, b) => Date.parse(a.raised_at) - Date.parse(b.raised_at))[0];
  if (!raised) return null;
  const at = Date.parse(raised.raised_at);
  const readingIndex = verdicts.filter((v) => {
    const t = Date.parse(v.timestamp);
    return v.station_id === stationId && t >= since && t < at;
  }).length;
  return { alert: raised, readingIndex };
}
