/**
 * One mapping from the backend's severity to the console's station state.
 *
 * The contract says `NORMAL | WATCH | SUSPICIOUS | CRITICAL`, or null when a
 * station has never been assessed (ADR-0060). Null stays null here: it is the
 * one place a missing status could be quietly turned into "normal", so it is the
 * one place that must not.
 */
import type { Schemas, StationSummary } from "@/lib/api/client";
import type { StationState } from "@/components/state/Figure";

type Severity = Schemas["Severity"];

const STATE: Record<Severity, StationState> = {
  NORMAL: "normal",
  WATCH: "watch",
  SUSPICIOUS: "suspicious",
  CRITICAL: "critical",
};

export function toStationState(severity: Severity | null | undefined): StationState | null {
  return severity ? STATE[severity] : null;
}

export type StateCounts = Record<StationState | "unassessed", number>;

export function countByState(stations: readonly Pick<StationSummary, "status">[]): StateCounts {
  const counts: StateCounts = { normal: 0, watch: 0, suspicious: 0, critical: 0, unassessed: 0 };
  for (const station of stations) counts[toStationState(station.status) ?? "unassessed"] += 1;
  return counts;
}
