/**
 * The network at a glance: how many stations sit in each state.
 *
 * Most urgent first, and "never assessed" as its own tile — folding it into
 * "normal" would make the count claim health nothing has measured (ADR-0060).
 * Each tile carries its state's ink as a bar and its name as text, so colour is
 * never the only channel (section 15.4).
 */
import type { StationSummary } from "@/lib/api/client";
import { countByState, type StateCounts } from "@/lib/state/severity";

const TILES: { key: keyof StateCounts; label: string; ink: string | null }[] = [
  { key: "critical", label: "Critical", ink: "var(--sg-state-critical)" },
  { key: "suspicious", label: "Suspicious", ink: "var(--sg-state-suspicious)" },
  { key: "watch", label: "Watch", ink: "var(--sg-state-watch)" },
  { key: "normal", label: "Normal", ink: "var(--sg-state-normal)" },
  { key: "unassessed", label: "Never assessed", ink: null },
];

export function CountTiles({ stations }: { stations: readonly Pick<StationSummary, "status">[] }) {
  const counts = countByState(stations);
  return (
    <div className="grid h-full grid-cols-5 gap-px bg-rule">
      {TILES.map(({ key, label, ink }) => (
        <div
          key={key}
          role="group"
          aria-label={label}
          className="flex flex-col justify-between gap-3 bg-surface px-5 py-4"
        >
          <span
            aria-hidden="true"
            className="block h-1 w-8 rounded-full"
            style={
              ink
                ? { background: ink }
                : { border: "1px solid var(--sg-rule-strong)", background: "transparent" }
            }
          />
          <span
            className="text-5xl font-semibold leading-none tracking-tight"
            style={{
              fontVariantNumeric: "tabular-nums",
              color: counts[key] === 0 ? "var(--sg-muted)" : "var(--sg-text)",
            }}
          >
            {counts[key]}
          </span>
          <span className="text-xs text-muted">{label}</span>
        </div>
      ))}
    </div>
  );
}
