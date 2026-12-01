/**
 * The station's last 30 days as a strip of four-hour blocks, a block lit in the
 * hue of the most severe alert raised in it, and the count of distinct clock hours with an alert.
 *
 * "Last 30 days" ends at the station's last report, not at the wall clock: the
 * demo replays a recorded year, and counting back from today would show an
 * empty month. When paging cut the alert list short, the count says "at least".
 */
import type { AlertSummary } from "@/lib/api/client";
import { stateColour } from "@/lib/state/colour";
import { toStationState } from "@/lib/state/severity";

const RANK = { NORMAL: 0, WATCH: 1, SUSPICIOUS: 2, CRITICAL: 3 } as const;
type Severity = AlertSummary["severity"];

const DAYS = 30;
const BLOCK_HOURS = 4;
const HOUR = 3_600_000;
const BLOCKS = (DAYS * 24) / BLOCK_HOURS;

export function flaggedHours(alerts: readonly AlertSummary[], until: string) {
  const end = new Date(until).getTime();
  const start = end - DAYS * 24 * HOUR;
  const blocks: (Severity | null)[] = Array.from({ length: BLOCKS }, () => null);
  const hours = new Set<number>();
  for (const a of alerts) {
    const t = new Date(a.raised_at).getTime();
    if (Number.isNaN(t) || t <= start || t > end) continue;
    hours.add(Math.floor(t / HOUR));
    const i = Math.min(BLOCKS - 1, Math.floor((t - start) / (BLOCK_HOURS * HOUR)));
    const held = blocks[i];
    if (!held || RANK[a.severity] > RANK[held]) blocks[i] = a.severity;
  }
  return { hours: hours.size, blocks };
}

type Props = { alerts: readonly AlertSummary[]; total: number; until: string | null };

export function FlaggedHours({ alerts, total, until }: Props) {
  if (!until) return <p className="text-sm text-muted">No reports yet</p>;
  const { hours, blocks } = flaggedHours(alerts, until);
  const count = `${total > alerts.length ? "at least " : ""}${hours} flagged hour${hours === 1 ? "" : "s"}`;
  return (
    <div>
      <div className="mb-2 flex justify-between text-sm text-muted">
        <span>Last 30 days</span>
        <span>{count}</span>
      </div>
      <div className="grid grid-flow-col grid-rows-6 gap-[3px]" aria-hidden="true">
        {blocks.map((severity, i) => (
          <i
            key={i}
            className="h-[5px] w-[5px] rounded-full"
            style={{ background: severity ? stateColour(toStationState(severity)) : "var(--sg-control)" }}
          />
        ))}
      </div>
    </div>
  );
}
