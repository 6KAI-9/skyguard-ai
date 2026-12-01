/**
 * A reading placed inside its own last 24 hours: a track from the 24-hour low
 * to the high, a marker at the reading, the ends printed. A reading outside the
 * range is pinned to that end and the caption says so. With no reading there
 * is no marker; with no history there is no range — each is said in words.
 * Hovering or focusing the row shows its details.
 */
import type { ReactNode } from "react";

type Props = {
  label: string;
  value: number | null;
  low: number | null;
  high: number | null;
  unit: string;
  digits: number;
  /** The variable the newest verdict flagged: drawn in the state hue it was flagged at. */
  hot?: string | null;
  details?: readonly (readonly [string, ReactNode])[];
};

export function RangeMeter({ label, value, low, high, unit, digits, hot = null, details = [] }: Props) {
  const fmt = (v: number) => v.toFixed(digits);
  const ranged = value !== null && low !== null && high !== null;
  const caption = !ranged
    ? null
    : value > high
      ? "above 24 h range"
      : value < low
        ? "below 24 h range"
        : "24 h range";
  const left = ranged ? (high === low ? 50 : Math.min(Math.max((value - low) / (high - low), 0), 1) * 100) : 0;

  return (
    <div tabIndex={0} className="group relative py-2 outline-none">
      <div className="flex items-baseline justify-between">
        <span className="text-[15px] text-soft">{label}</span>
        {value === null ? (
          <span className="text-sm text-muted">No reading yet</span>
        ) : (
          <span className="text-lg tabular-nums" style={{ color: hot ?? "var(--sg-text)" }}>
            {fmt(value)}
            <span className="text-xs text-muted"> {unit}</span>
          </span>
        )}
      </div>
      <div className="relative mt-2 h-[3px] rounded-full bg-control">
        {ranged ? (
          <i
            data-testid="range-marker"
            className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full"
            style={{ left: `${Math.round(left * 100) / 100}%`, background: hot ?? "var(--sg-text)" }}
          />
        ) : null}
      </div>
      <div className="mt-1.5 flex justify-between text-xs text-muted tabular-nums">
        {ranged ? (
          <>
            <span>{fmt(low)}</span>
            <span>{caption}</span>
            <span>{fmt(high)}</span>
          </>
        ) : value !== null ? (
          <span>No 24 h history yet</span>
        ) : null}
      </div>
      {details.length > 0 ? (
        <div
          role="tooltip"
          className="pointer-events-none absolute right-full top-0 z-20 mr-3 hidden w-56 rounded-xl border border-rule bg-surface p-3 text-xs shadow-lg group-hover:block group-focus:block"
        >
          <p className="mb-2 flex justify-between">
            <span className="text-text">{label}</span>
            <span className="text-muted">last 24 h</span>
          </p>
          <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 text-muted">
            {details.map(([k, v]) => (
              <div key={k} className="contents">
                <dt>{k}</dt>
                <dd className="text-right text-text tabular-nums">{v}</dd>
              </div>
            ))}
          </dl>
        </div>
      ) : null}
    </div>
  );
}
