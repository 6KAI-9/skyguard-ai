/**
 * The Command Centre's one-line account of the network, under its title.
 *
 * Counts come from `countByState`, so an unassessed station is named as such
 * and never counted as normal (ADR-0060). Freshness is stated only from a frame
 * that actually arrived: before the first one the line says it is waiting, and
 * with the socket down it says it is reconnecting rather than "live".
 */
import type { StationSummary } from "@/lib/api/client";
import { countByState } from "@/lib/state/severity";

const ORDER = ["normal", "watch", "suspicious", "critical"] as const;

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function freshness(lastFrameAt: number | null, now: number): string {
  if (lastFrameAt === null) return "Live, waiting for the first reading";
  const seconds = Math.max(0, Math.floor((now - lastFrameAt) / 1000));
  if (seconds === 0) return "Live, updated just now";
  if (seconds < 60) return `Live, updated ${plural(seconds, "second")} ago`;
  return `Live, updated ${plural(Math.floor(seconds / 60), "minute")} ago`;
}

export function networkSummary(
  stations: readonly Pick<StationSummary, "status">[],
  connected: boolean,
  lastFrameAt: number | null,
  now: number,
): string {
  const counts = countByState(stations);
  const parts = ORDER.filter((state) => counts[state] > 0).map((state) => `${counts[state]} ${state}`);
  if (counts.unassessed > 0) parts.push(`${counts.unassessed} not yet assessed`);
  const stream = connected ? freshness(lastFrameAt, now) : "Reconnecting to the stream";
  return [plural(stations.length, "station"), parts.join(", "), stream].filter(Boolean).join(" · ");
}
