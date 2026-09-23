/**
 * The chart primitive: hand-written SVG, not a chart library (P8.3 plan).
 *
 * Values are drawn where they were measured and never animated — a spike eased
 * in understates its abruptness, and abruptness is what separates a sensor fault
 * from weather (spec section 4). Missing readings are gaps (`linePath`). The
 * only motion is emphasis on a flagged reading: a ring around a point already
 * plotted at full height, pulsing only when reduced motion is not requested
 * (`.sg-pulse` in globals.css).
 */
import { formatIstClock } from "@/lib/format/time";
import { domainOf, linePath, type Sample } from "@/lib/charts/path";

export type Series = { label: string; points: readonly Sample[]; ink: string; dashed?: boolean };

const WIDTH = 640;
const PAD = { left: 48, right: 12, top: 8, bottom: 22 };
const TABULAR = { fontVariantNumeric: "tabular-nums" } as const;

export function TimeSeries({
  title,
  series,
  height = 160,
  unit,
  flagged = [],
  yDomain,
}: {
  title: string;
  series: readonly Series[];
  height?: number;
  unit?: string;
  /** Timestamps (ms) of readings to ring, on the first series. */
  flagged?: readonly number[];
  /** A fixed value range, e.g. [0, 1] for a score; otherwise fitted to the data. */
  yDomain?: [number, number];
}) {
  const all = series.flatMap((s) => s.points);
  const values = domainOf(all.map((p) => p.v));
  const times = all.map((p) => p.t);

  if (!values || times.length === 0) {
    return (
      <figure className="m-0">
        <figcaption className="mb-1 text-xs text-muted">{title}</figcaption>
        <p className="py-6 text-sm text-muted">No readings yet.</p>
      </figure>
    );
  }

  const [v0, v1] = yDomain ?? values;
  const t0 = Math.min(...times);
  const t1 = Math.max(...times);
  const x = (t: number) => PAD.left + ((t - t0) / Math.max(t1 - t0, 1)) * (WIDTH - PAD.left - PAD.right);
  const y = (v: number) => PAD.top + (1 - (v - v0) / (v1 - v0)) * (height - PAD.top - PAD.bottom);
  const ticks = [0, 1 / 3, 2 / 3, 1].map((f) => t0 + f * (t1 - t0));
  const first = series[0];

  return (
    <figure className="m-0">
      <figcaption className="mb-1 flex flex-wrap items-baseline justify-between gap-2 text-xs">
        <span className="text-muted">
          {title}
          {unit ? ` (${unit})` : ""}
        </span>
        <span className="flex gap-4">
          {series.map((s) => (
            <span key={s.label} className="inline-flex items-center gap-1.5 text-muted">
              <svg width="16" height="6" aria-hidden="true">
                <line
                  x1="0"
                  y1="3"
                  x2="16"
                  y2="3"
                  stroke={s.ink}
                  strokeWidth="1.5"
                  strokeDasharray={s.dashed ? "3 2" : undefined}
                />
              </svg>
              {s.label}
            </span>
          ))}
        </span>
      </figcaption>
      <svg viewBox={`0 0 ${WIDTH} ${height}`} className="w-full" role="img" aria-label={`${title} chart`}>
        {[v0, (v0 + v1) / 2, v1].map((v) => (
          <g key={v}>
            <line x1={PAD.left} x2={WIDTH - PAD.right} y1={y(v)} y2={y(v)} stroke="var(--sg-rule)" strokeWidth="1" />
            <text x={PAD.left - 6} y={y(v) + 3} textAnchor="end" fontSize="10" fill="var(--sg-muted)" style={TABULAR}>
              {formatTick(v)}
            </text>
          </g>
        ))}
        {ticks.map((t) => (
          <text key={t} x={x(t)} y={height - 6} textAnchor="middle" fontSize="10" fill="var(--sg-muted)" style={TABULAR}>
            {formatIstClock(t)}
          </text>
        ))}
        <text x={WIDTH - PAD.right} y={PAD.top + 8} textAnchor="end" fontSize="10" fill="var(--sg-muted)">
          IST
        </text>
        {series.map((s) => (
          <path
            key={s.label}
            d={linePath(s.points, x, y)}
            fill="none"
            stroke={s.ink}
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeDasharray={s.dashed ? "4 3" : undefined}
          />
        ))}
        {first
          ? flagged.map((t) => {
              const point = first.points.find((p) => p.t === t);
              if (!point || point.v === null) return null;
              return (
                <circle
                  key={t}
                  className="sg-pulse"
                  cx={x(t)}
                  cy={y(point.v)}
                  r="6"
                  fill="none"
                  stroke="var(--sg-state-critical)"
                  strokeWidth="2"
                />
              );
            })
          : null}
      </svg>
    </figure>
  );
}

export function Sparkline({
  points,
  label,
  ink = "var(--sg-text)",
}: {
  points: readonly Sample[];
  label: string;
  ink?: string;
}) {
  const values = domainOf(points.map((p) => p.v));
  if (!values || points.length === 0) {
    return <svg role="img" aria-label={`${label}: no readings yet`} viewBox="0 0 120 32" className="h-8 w-full" />;
  }
  const t0 = points[0].t;
  const t1 = points[points.length - 1].t;
  const x = (t: number) => 2 + ((t - t0) / Math.max(t1 - t0, 1)) * 116;
  const y = (v: number) => 30 - ((v - values[0]) / (values[1] - values[0])) * 28;
  return (
    <svg role="img" aria-label={label} viewBox="0 0 120 32" className="h-8 w-full" preserveAspectRatio="none">
      <path d={linePath(points, x, y)} fill="none" stroke={ink} strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

function formatTick(v: number): string {
  const magnitude = Math.abs(v);
  return magnitude >= 100 ? v.toFixed(0) : magnitude >= 10 ? v.toFixed(1) : v.toFixed(2);
}
