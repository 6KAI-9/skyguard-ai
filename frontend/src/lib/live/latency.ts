/**
 * Detection latency for FaultLab's readout (§15.2 row 5).
 *
 * The injection's `starts_at` is the stream's own timestamp for the first
 * faulted reading, so the search runs in stream time: the injected station's
 * first verdict at or after that instant whose severity is not NORMAL.
 * `readingIndex` counts that station's verdicts from the fault's start, so 0
 * means the very first faulted reading was flagged.
 */
import type { InferenceVerdict } from "@/lib/api/client";

export function firstFlaggedAfter(
  verdicts: readonly InferenceVerdict[],
  stationId: string,
  sinceIso: string,
): { verdict: InferenceVerdict; readingIndex: number } | null {
  const since = Date.parse(sinceIso);
  let index = 0;
  for (const verdict of verdicts) {
    if (verdict.station_id !== stationId || Date.parse(verdict.timestamp) < since) continue;
    if (verdict.anomaly.severity !== "NORMAL") return { verdict, readingIndex: index };
    index += 1;
  }
  return null;
}
